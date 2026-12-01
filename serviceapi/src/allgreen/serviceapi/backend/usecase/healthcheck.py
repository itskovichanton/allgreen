import json
import traceback
from dataclasses import dataclass, asdict, field
from datetime import datetime, timedelta
from urllib.parse import urlparse

from fastcore.parallel import threaded
from retrying import retry
from src.mybootstrap_core_itskovichanton.alerts import AlertService
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.utils import silent_catch
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_fastapi_itskovichanton.utils import parse_response
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.serviceapi.backend.apis.agent import Agent
from src.allgreen.serviceapi.backend.entity.common import Deploy, HealthcheckResult, MachineHealthcheckResult, is_failed, \
    is_warning, Machine
from src.allgreen.serviceapi.backend.repo.healthcheck import HealthcheckRepo
from src.allgreen.serviceapi.backend.repo.machine_healthcheck import MachineHealthcheckRepo
from src.allgreen.serviceapi.backend.repo.schema import database
from src.allgreen.serviceapi.backend.usecase.deploy_reanimator import DeployReanimatorUseCase
from src.allgreen.serviceapi.backend.usecase.healthcheck_settings import HealthcheckSettings
from src.allgreen.serviceapi.backend.usecase.list_deploys import ListDeploysUseCase
from src.allgreen.serviceapi.backend.usecase.list_machines import ListMachinesUseCase
from src.allgreen.serviceapi.common.events import event_bus, EVENT_DEPLOY_HEALTHCHECK_BAD, EVENT_DEPLOY_HEALTHCHECK_FIXED, \
    EVENT_MACHINE_HEALTHCHECK_BAD, EVENT_MACHINE_HEALTHCHECK_FIXED, EVENT_MACHINE_DISK_OVER_USED, \
    EVENT_MACHINE_UNAVAILABLE, EVENT_MACHINE_CPU_OVER_USED, EVENT_MACHINE_RAM_OVER_USED, \
    EVENT_DEPLOY_HEALTHCHECK_WARNING, EVENT_DEPLOY_HEALTHCHECK_WARNING_FIXED, EVENT_MACHINE_HEALTHCHECK_UPDATED, \
    EVENT_DEPLOY_HEALTHCHECK_NORMAL, EVENT_DEPLOY_HEALTHCHECK_COMPLETED


def _get_by_proj(project, m, default):
    if not m:
        return default
    return m.get(project) or default


@dataclass
class _Auth:
    username: str = ""
    password: str = ""


@dataclass
class _Config:
    auth: _Auth = field(default_factory=_Auth)
    url: str = ""
    ignore_dev_deploys: bool = True
    ignore_dev_machines: bool = True
    db_response_max_time_sec: dict = None
    server_response_max_time_sec: dict = None
    external_urls_response_max_time_sec: dict = None
    port_max_latency_seconds = 10

    def get_db_response_max_time_sec(self, project):
        return _get_by_proj(project, self.db_response_max_time_sec, None)

    def get_server_response_max_time_sec(self, project):
        return _get_by_proj(project, self.server_response_max_time_sec, None)

    def get_external_urls_response_max_time_sec(self, project):
        return _get_by_proj(project, self.external_urls_response_max_time_sec, None)


def _rollback_db():
    try:
        if not database.is_closed():
            database.rollback()
    except Exception:
        try:
            database.close()
        except Exception:
            pass


def _used_percent(part) -> float | None:
    if not part:
        return None
    try:
        value = float(part.used_perc()) * 100
    except Exception:
        return None
    if value < 0:
        return None
    return value


def _get_health_symptoms(machine: Machine, limits: dict):
    info = machine.info
    found = set()
    if not info:
        return found
    if info.connection_error:
        found.add(EVENT_MACHINE_UNAVAILABLE)
        return found
    disk = _used_percent(info.disk)
    cpu = _used_percent(info.cpu)
    ram = _used_percent(info.ram)
    if disk is not None and disk >= float(limits.get("disk_used_percent", 80)):
        found.add(EVENT_MACHINE_DISK_OVER_USED)
    if cpu is not None and cpu >= float(limits.get("cpu_used_percent", 98)):
        found.add(EVENT_MACHINE_CPU_OVER_USED)
    if ram is not None and ram >= float(limits.get("ram_used_percent", 90)):
        found.add(EVENT_MACHINE_RAM_OVER_USED)
    return found


def _remove_old(a):
    return [x for x in a if x.get("ago_sec", 4000) < 3600]


def _parse_host(url):
    return urlparse(url).hostname


def _normalize_urls(urls: set[str]) -> set[str]:
    result = set()
    for url in urls:
        parsed = urlparse(url)

        scheme = parsed.scheme
        host = parsed.hostname

        # If port is missing, use the default for the scheme
        if parsed.port:
            port = parsed.port
        else:
            port = 443 if scheme == "https" else 80

        result.add(f"{scheme}://{host}:{port}")
    return result


def _find_check(results, check_name: str):
    r = next((x for x in results if x['checker'] == check_name), None)
    if r:
        return r["output"]


def _prepare_url(a, ip):
    return a.replace("localhost", ip).replace("127.0.0.1", ip)


@bean(config=("healthcheck", _Config, _Config()))
class HealthcheckUseCase:
    list_deploys_uc: ListDeploysUseCase
    list_machines_uc: ListMachinesUseCase
    healthcheck_repo: HealthcheckRepo
    machine_healthcheck_repo: MachineHealthcheckRepo
    alerts: AlertService
    logger_service: LoggerService
    agent: Agent
    deploy_reanimator_uc: DeployReanimatorUseCase
    settings: HealthcheckSettings

    def init(self, **kwargs):
        self._session = self.logger_service.get_logged_session("healthcheck")
        if self.config.auth.username:
            self._session.auth = (self.config.auth.username, self.config.auth.password)
        self._session.timeout = (30, 30)
        self._check_statuses: dict[str, datetime] = {}
        self._start_check_machines_hc()
        self._start_check_deploys_hc()

    def _limit(self, project, mapping, key: str):
        override = _get_by_proj(project, mapping, None)
        if override:
            return override
        return self.settings.snapshot()[key]

    @threaded
    def _start_check_machines_hc(self):
        while True:
            try:
                self._check_machines_hc()
            except BaseException:
                traceback.print_exc()
                _rollback_db()
            self.settings.wake_machines.wait(6 * 60)
            self.settings.wake_machines.clear()

    @threaded
    def _start_check_deploys_hc(self):
        while True:
            try:
                self._check_deploys_hc()
            except BaseException:
                traceback.print_exc()
                _rollback_db()
            interval = max(30, int(self.settings.snapshot()["check_interval_sec"]))
            self.settings.wake.wait(interval)
            self.settings.wake.clear()

    def _process_healthcheck(self, deploy: Deploy, healthcheck_result: HealthcheckResult):

        result = healthcheck_result.result

        if result.get("status") == "success":
            self.deploy_reanimator_uc.reset_stats(deploy.systemd_name)

        results = result.get("results") or []
        if not results:
            err = result.get("error")
            if err:
                results.append({"checker": "_heartbeat", "passed": False, "output": err["message"]})
            if not results:
                return

        self._process_specific_health_checks(deploy, results)

        warnings = [x for x in results if is_warning(x)]
        if warnings:
            event_bus.emit(EVENT_DEPLOY_HEALTHCHECK_WARNING, deploy, healthcheck_result)

        failed_checks = [x for x in results if is_failed(x)]
        last_check_failed_time = self._check_statuses.get(deploy.systemd_name)
        if not healthcheck_result.result.get("results"):
            healthcheck_result.result["results"] = results
        if failed_checks:
            if (not last_check_failed_time) or (datetime.now() - last_check_failed_time > timedelta(minutes=10)):
                self._check_statuses[deploy.systemd_name] = datetime.now()
                event_bus.emit(EVENT_DEPLOY_HEALTHCHECK_BAD, deploy, healthcheck_result)
        elif last_check_failed_time:
            self._check_statuses.pop(deploy.systemd_name, None)
            event_bus.emit(EVENT_DEPLOY_HEALTHCHECK_FIXED, deploy, healthcheck_result)

        normal_checks = [x for x in results if not (is_warning(x) or is_failed(x))]
        for check in normal_checks:
            event_bus.emit(EVENT_DEPLOY_HEALTHCHECK_NORMAL, deploy, check)

        hc_in_db = self.healthcheck_repo.find_by_service_name(deploy.systemd_name)
        if hc_in_db and hc_in_db.sentry_key and hc_in_db.sentry_project_id:
            healthcheck_result.sentry_key = hc_in_db.sentry_key
            healthcheck_result.sentry_project_id = hc_in_db.sentry_project_id
        event_bus.emit(EVENT_DEPLOY_HEALTHCHECK_COMPLETED, healthcheck_result, deploy)

    def _check_deploy_health(self, deploy: Deploy) -> HealthcheckResult:

        if deploy.healthcheck_result:
            if not deploy.healthcheck_result.service_name:
                deploy.healthcheck_result.service_name = deploy.systemd_name

        r = HealthcheckResult(service_name=deploy.systemd_name)
        try:
            if not deploy.port:
                raise CoreException(
                    message=f"Port not available, statuses={deploy.active}, {deploy.status}, {deploy.load}",
                )
            req = self._request_deploy_healthcheck(deploy)
            if req.status_code == 404:
                r.result = {
                    "results": [{"checker": "_heartbeat", "passed": True, "output": "healthcheck is not supported"}]}
            else:
                r.result = parse_response(req)

            if type(r.result) == str:
                r.result = json.loads(r.result)

        except BaseException as ex:
            r.result = {"error": {"message": str(ex)}}
        r.time = datetime.now()
        return r

    @silent_catch
    def _check_deploys_hc(self):
        rules = self.settings.snapshot()
        filter = None
        if rules["ignore_dev_deploys"]:
            filter = Deploy(env="prod")
        deploys = self.list_deploys_uc.find(filter=filter, with_machines=True, with_healthcheck=True).deploys
        disabled_deploys = self.healthcheck_repo.get_disabled_deploys()
        for deploy in deploys:
            if deploy.name and (deploy.systemd_name not in disabled_deploys):
                if ((':/healthcheck' in deploy.internal_url) or (
                        rules["ignore_dev_deploys"] and ((deploy.env or "") != "prod"))):
                    continue
                healthcheck_result = self._check_deploy_health(deploy)
                self._process_healthcheck(deploy, healthcheck_result)
                self.healthcheck_repo.save(healthcheck_result)

    def _check_machines_hc(self):
        rules = self.settings.snapshot()
        filter = None
        if rules["ignore_dev_machines"]:
            filter = Machine(env="prod")
        for machine_ip, machine in self.list_machines_uc.find(filter).items():

            bad_health_symptoms = _get_health_symptoms(machine, rules)
            if machine.info:
                try:
                    self.machine_healthcheck_repo.save(
                        MachineHealthcheckResult(machine=machine.info, symtomps=bad_health_symptoms)
                    )
                except Exception:
                    traceback.print_exc()
                    _rollback_db()

            if rules["ignore_dev_machines"] and ((machine.env or "") != "prod"):
                continue

            last_check_failed_time = self._check_statuses.get(machine_ip)
            if bad_health_symptoms:
                if (not last_check_failed_time) or (datetime.now() - last_check_failed_time > timedelta(minutes=10)):
                    self._check_statuses[machine_ip] = datetime.now()
                    event_bus.emit(EVENT_MACHINE_HEALTHCHECK_BAD, bad_health_symptoms, machine)
            elif last_check_failed_time:
                self._check_statuses.pop(machine_ip, None)
                event_bus.emit(EVENT_MACHINE_HEALTHCHECK_FIXED, machine)
            else:
                event_bus.emit(EVENT_MACHINE_HEALTHCHECK_UPDATED, machine)

    @retry(wait_fixed=100, stop_max_attempt_number=5)
    def _request_deploy_healthcheck(self, deploy: Deploy):
        return self._session.get(url=f"{deploy.internal_url}/healthcheck", timeout=30)

    def _process_specific_health_checks(self, deploy: Deploy, results: list[dict]):
        self._process_outcoming_requests_stats(deploy, results)
        self._process_db_stats(deploy, results)
        self._process_server_stats(deploy, results)

    def _process_server_stats(self, deploy, results):

        def calc_avg_response_time_sec(data):
            data = data.get('time')
            return int(data['basic_stats']['avg_response_time']) / 1000.0 if data else 0

        def has_problem(data):
            d = data.get('responses') or {}
            for k in ["500", "502"]:
                a = d.get(k)
                if a:
                    a = a.get(f'last urls for code={k}')
                    if a:
                        max_ago = max(a, key=lambda x: x['ago_sec'])['ago_sec']
                        if max_ago < 20 * 60:
                            return True

            return calc_avg_response_time_sec(data) >= self._limit(deploy.name, self.config.server_response_max_time_sec, "server_response_max_time_sec")

        def collapse_by_url(data_list):
            collapsed = {}
            for item in data_list:
                url = item["url"]
                if url not in collapsed or item.get("ago_sec", 0) < collapsed[url].get("ago_sec", 0):
                    collapsed[url] = item
            return _remove_old(list(collapsed.values()))

        def collect_api_problems(d, code, problems):
            d = d.get(str(code))
            if d:
                k = f"last urls for code={code}"
                x = d.get(k)
                if x:
                    x = collapse_by_url(x)
                if x:
                    problems.append(f'API errors with code={code}\n' + json.dumps(x, ensure_ascii=True))

        def get_problem_desc(data: dict):

            problems = []

            d = data.get('responses')
            if d:
                for code in (500, 502):
                    collect_api_problems(d, code, problems)

            d = data.get('time')
            if d:
                avg_response_time_sec = calc_avg_response_time_sec(data)
                if avg_response_time_sec >= self._limit(deploy.name, self.config.server_response_max_time_sec, "server_response_max_time_sec"):
                    problems.append(
                        f"Average server response time is {avg_response_time_sec:.2f} sec > {self._limit(deploy.name, self.config.server_response_max_time_sec, 'server_response_max_time_sec')} sec, details: {data['time']}")

                most_long_requests = d['basic_stats'].pop('most_long_requests', None)
                if most_long_requests:
                    problems.append("Slowest requests")
                    problems.append(json.dumps(most_long_requests, ensure_ascii=True))

            if not (data["responses"] or data["time"]):
                return "no requests yet"

            return ("\n".join(problems)).strip()

        self._preprocess_warning_check(deploy, results, "_server_stats", has_problem, get_problem_desc)

    def _process_outcoming_requests_stats(self, deploy, results):

        def has_problem(data):
            for service, hc in data.items():
                # main_url_stats = hc.get("main-url-availability")
                # if main_url_stats and main_url_stats["status"] != "available":
                #     return True
                for url, url_stats in (hc.get("stats_by_url") or {}).items():
                    if url_stats.get("ago_sec", 4000) > 60 * 20:
                        continue
                    response_statuses = url_stats.get("response_statuses")
                    if response_statuses:
                        for http_code in (401, 403, 500, 502):
                            if response_statuses.get(str(http_code)) and url_stats:
                                return True
                    if url_stats.get("avg_time", 0) > self._limit(deploy.name, self.config.external_urls_response_max_time_sec, "external_urls_response_max_time_sec"):
                        return True
            return False

        def collapse_by_http_code(data_list):
            collapsed = {}
            for item in data_list:
                code = item["code"]
                if code not in collapsed or item.get("ago_sec", 0) < collapsed[code].get("ago_sec", 0):
                    collapsed[code] = item
            return _remove_old(list(collapsed.values()))

        def get_problem_desc(data):

            problems = {}
            affected_urls = set()

            for service, hc in data.items():

                problems[service] = {}

                main_url_stats = hc.get("main-url-availability")
                if main_url_stats:
                    url = _prepare_url(f"http://{main_url_stats['host']}:{main_url_stats.get('port') or 443}",
                                       deploy.machine.ip)
                    affected_urls.add(url)
                    if main_url_stats["status"] != "available":
                        problems[service] = {"url": url, "status": main_url_stats['status']}

                url_problems = []
                for url, url_stats in (hc.get("stats_by_url") or {}).items():

                    url = _prepare_url(url, deploy.machine.ip)
                    problems[service]['url'] = url
                    affected_urls.add(url)

                    response_statuses = url_stats.get("response_statuses")
                    if response_statuses:
                        status_problems = {}
                        for http_code in (401, 403, 500):
                            http_code = str(http_code)
                            err_count = response_statuses.get(http_code)
                            if err_count:
                                status_problems[http_code] = {"code": http_code,
                                                              "count": err_count,
                                                              "ago_sec": url_stats.get("ago_sec")}
                        if status_problems:
                            url_problems.append(json.dumps(list(status_problems.values()), ensure_ascii=True))

                    if url_stats.get("connection_problem_actual"):
                        url_problems.append(
                            f"Connection errors: {url_stats['last_err']}, count={url_stats['connection_fail_count']}",
                        )

                    if url_stats.get("err_response_problem_actual"):
                        url_problems.append(
                            f"Response contains errors {url_stats['last_err_response']}, count={url_stats['err_response_count']}",
                        )

                    if url_stats.get("avg_time", 0) > self._limit(deploy.name, self.config.external_urls_response_max_time_sec, "external_urls_response_max_time_sec"):
                        url_problems.append(
                            f"response time is {url_stats['avg_time']:.2f} sec > {self._limit(deploy.name, self.config.external_urls_response_max_time_sec, 'external_urls_response_max_time_sec')} sec\n\ndetails\n{url_stats}",
                        )

                    if url_problems:
                        problems[service]["problems"] = url_problems

            affected_urls = {_prepare_url(a, deploy.machine.ip) for a in _normalize_urls(affected_urls)}
            affected_machines = list(
                self.list_machines_uc.find(use_cache=True, filter=Machine(category=deploy.machine.category)).keys())
            affected_urls = [a for a in affected_urls if _parse_host(a) in affected_machines]

            for url in affected_urls:
                try:
                    url_str = url
                    url = urlparse(url)
                    port_health = self.agent.get_port_health(url.hostname, url.port)
                    if port_health.latency_seconds > self.settings.snapshot()["port_max_latency_seconds"]:
                        limit = self.settings.snapshot()["port_max_latency_seconds"]
                        problems[f"availability:{url_str}"] = (f"[Port status {url.hostname}:{url.port}]:\n"
                                                               f"latency={port_health.latency_seconds} sec > {limit} sec, consider putting a load balancer on this port, details: {asdict(port_health)}")
                except:
                    ...

            s = []
            for service, problem in problems.items():
                if problem:
                    s.append(f"API responses for '{service}', URL={problems[service]['url']}")
                    problems_holder = problem.pop('problems', None)
                    if problems_holder:
                        try:
                            problems_holder = collapse_by_http_code([json.loads(x)[0] for x in problems_holder])
                            if problems_holder:
                                try:
                                    s.append(json.dumps(problems_holder, ensure_ascii=True))
                                except:
                                    s.append(str(problems_holder))
                            else:
                                s.append("No errors\n")
                        except:
                            s.append("No errors\n")
                    else:
                        s.append("No errors\n")
            return ("\n".join(s)) if s else problems

        self._preprocess_warning_check(deploy, results, "_outcoming_requests_stats", has_problem, get_problem_desc)

    def _process_db_stats(self, deploy, results):

        def calc_response_avg_time_sec(data):
            return int(data["avg"]) / 1000.0

        def has_problem(data):
            data = data["stats"]
            return calc_response_avg_time_sec(data) >= self._limit(deploy.name, self.config.db_response_max_time_sec, "db_response_max_time_sec")

        def get_problem_desc(data):
            data = data["stats"]
            most_long_requests = data.pop('most_long_requests', None)
            time_problem = ""
            if calc_response_avg_time_sec(data) > self._limit(deploy.name, self.config.db_response_max_time_sec, "db_response_max_time_sec"):
                time_problem += (f"DB query processing time = {calc_response_avg_time_sec(data)} sec > "
                                 f"{self._limit(deploy.name, self.config.db_response_max_time_sec, 'db_response_max_time_sec')} sec, details: {data}")

            if most_long_requests:
                time_problem += ("\n\nSlowest queries:\n" +
                                 "\n".join(
                                     [f'{r["name"]}: elapsed={r["duration"]}ms' for r in most_long_requests]).strip())

            return ("\n\n".join([time_problem])).strip()

        self._preprocess_warning_check(deploy, results, "_db_stats", has_problem, get_problem_desc)

    def _preprocess_warning_check(self, deploy: Deploy, results: list[dict],
                                  check_name, has_problem_checker, get_problem_desc):
        try:
            data = _find_check(results, check_name)
            if (not data) or (data == "null"):
                return
            key = f"warning:{deploy.machine.ip}:{deploy.systemd_name}:{check_name}"
            data = json.loads(data)
            has_problem = has_problem_checker(data)
            if has_problem and (key not in self._check_statuses):
                self._check_statuses[key] = datetime.now()
                results.append({
                    "checker": f"{check_name}_warning",
                    "passed": False,
                    "output": f"warning:{get_problem_desc(data)}",
                })
            elif (not has_problem) and (key in self._check_statuses):
                self._check_statuses.pop(key, None)
                event_bus.emit(EVENT_DEPLOY_HEALTHCHECK_WARNING_FIXED, deploy, data)
            else:
                results.append({
                    "checker": check_name,
                    "passed": True,
                    "output": str(get_problem_desc(data)),
                })
        except BaseException:
            results.append({
                "checker": f"{check_name}_warning",
                "passed": True,
                "output": "warning:" + f"could not collect issues for '{check_name}': {traceback.format_exc()}",
            })
