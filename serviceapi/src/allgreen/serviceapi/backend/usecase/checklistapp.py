import datetime
import json
from collections import defaultdict
from dataclasses import dataclass
from time import sleep

from fastcore.parallel import threaded
from src.allgreen.jwt import JWT
from src.mybootstrap_core_itskovichanton.utils import trim_string, md5, trim_string_in_middle
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, ERR_REASON_ACCESS_DENIED
from src.allgreen.apis.alerts.alerts import Alerts, Alert

from src.allgreen.serviceapi.backend.apis.paas import PaaS
from src.allgreen.serviceapi.backend.entity.common import Machine, MachineInfo, MemoryVolume, HealthcheckResult, Deploy
from src.allgreen.serviceapi.backend.usecase.list_deploys import ListDeploysUseCase
from src.allgreen.serviceapi.common.events import EVENT_MACHINE_HEALTHCHECK_BAD, \
    EVENT_MACHINE_HEALTHCHECK_FIXED, add_event, EVENT_MACHINE_DISK_OVER_USED, EVENT_MACHINE_RAM_OVER_USED, \
    EVENT_MACHINE_CPU_OVER_USED, \
    EVENT_MACHINE_UNAVAILABLE, EVENT_MACHINE_HEALTHCHECK_UPDATED, EVENT_DEPLOY_HEALTHCHECK_WARNING, \
    EVENT_DEPLOY_HEALTHCHECK_WARNING_FIXED, EVENT_DEPLOY_HEALTHCHECK_BAD, EVENT_DEPLOY_HEALTHCHECK_FIXED, \
    EVENT_DEPLOY_HEALTHCHECK_NORMAL, EVENT_DEPLOY_ERRORS_RECEIVED


def norm(s):
    return s.encode('utf-8').decode('unicode_escape')


def _trim(a):
    return trim_string_in_middle(a, limit_left=100, limit_right=200)


def _get_error_details(data):
    try:
        data.pop("t")
        data.get("request").pop("request_headers")
        data.get("response").pop("response_headers")
    except:
        ...
    try:
        return json.dumps(data, ensure_ascii=True)
    except:
        return str(data)


def _retrieve_err_msg(a):
    try:
        message = a.get("message")
        if message:
            for s in ("Exception", "Error"):
                index = message.rfind(s)
                if index >= 0:
                    return message[2 + len(s) + index:]
        response = a.get("response")
        if response:
            body = response.get("body")
            if body:
                if isinstance(body, str):
                    body = json.loads(body)
                err = body.get("error")
                if err:
                    return err.get("message")
    except:
        ...
    return str(a)


def _get_machine_msg(machine: Machine):
    return f"""Диск = {int(100 * machine.info.disk.used_perc()) if machine.info.disk else "?"}%, RAM = {int(100 * machine.info.ram.used_perc()) if machine.info.ram else "?"}%, CPU = {int(100 * machine.info.cpu.used_perc()) if machine.info.cpu else "?"}%"""


def warn(msg):
    return f"warning:{str(msg)}"


@dataclass
class Item:
    id: int | str
    name: str
    message: str
    country: str
    hasError: bool = False
    ttl: datetime.timedelta = None
    updatedAt: datetime.datetime = None
    createdAt: datetime.datetime = None


symptoms_desc = {
    EVENT_MACHINE_RAM_OVER_USED: "не хватает ОЗУ",
    EVENT_MACHINE_DISK_OVER_USED: "диск почти заполнен",
    EVENT_MACHINE_CPU_OVER_USED: "высокая нагрузка на CPU",
    EVENT_MACHINE_UNAVAILABLE: "не доступна!",
}

checker_desc = {
    "_db_stats_warning": "БД",
    "_server_stats_warning": "http-ответы",
    "_outcoming_requests_stats_warning": "Исходящие http-запросы",
    "_check_db": "БД",
    "_db_stats": "БД",
    "_outcoming_requests_stats": "Исходящие http-запросы",
    "_check_redis": "redis",
    "_server_stats": "http-ответы",
    "_important_moments": "Важные события",
    "_cert_expiration": "Истечение срока сертификатов",
}

countries = {
    "ru": "рф",
    "kg": "кг",
    "kz": "кз",
    "az": "аз",
}


def _get_symptoms_desc(symptoms):
    return ", ".join([symptoms_desc.get(s) or s for s in symptoms])


def _get_checker_desc(checker):
    return checker_desc.get(checker) or checker


def _get_country(country):
    return countries.get(country) or country


@bean(paas_host="paas.url")
class CheckListAppBackendUseCase:
    paas_admin: PaaS
    jwt: JWT
    alerts: Alerts
    list_deploys_uc: ListDeploysUseCase

    def login(self, kwargs):
        return self.paas_admin.login(**kwargs)

    def get_list(self, auth=None) -> list[Item]:
        errors_only = False
        if isinstance(auth, dict):
            errors_only = bool(auth.get("errors_only"))
        self._validate_auth(auth)
        items = list(self._items.values())
        if errors_only:
            items = [item for item in items if item.hasError]
        return items

    def _push(self, a: Item):

        now = datetime.datetime.now()
        for x, y in self._items.items():
            if y.ttl and now - y.createdAt > y.ttl:
                self._items.pop(x, None)

        a.name = a.name.upper()
        if not isinstance(a, int):
            a.id = hash(a.id)
        now = datetime.datetime.now()
        if not a.createdAt:
            a.createdAt = now
        from_last_updated_at = now - (a.updatedAt or now)
        old = self._items.get(a.id)
        a.updatedAt = now
        self._items[a.id] = a
        if ((not (old and old.hasError)) and a.hasError) or from_last_updated_at.seconds > 300:
            self._on_new_error(a)

    def _on_deploy_healthcheck_bad(self, deploy: Deploy, healthcheck_result: HealthcheckResult):
        self._push(
            Item(country=deploy.machine.country, name=f"⚙️ {deploy.name}",
                 hasError=True,
                 message=f"{json.dumps(healthcheck_result.result)}\n\nМашина: {deploy.machine.ip} ({deploy.machine.name})",
                 id=f"deploy-healthcheck:{deploy.systemd_name}-hc"),
        )

    def _on_deploy_healthcheck_fixed(self, deploy: Deploy, healthcheck_result: HealthcheckResult):
        self._push(
            Item(country=deploy.machine.country, name=f"⚙️ {deploy.name}",
                 hasError=False,
                 message=f"{json.dumps(healthcheck_result)}\n\nМашина: {deploy.machine.ip} ({deploy.machine.name})",
                 id=f"deploy-healthcheck:{deploy.systemd_name}-hc"),
        )

    def _push_machine_info(self, machine: Machine, message, has_error):
        self._push(Item(country=machine.country, name=f"🖥  Машина {machine.ip} - [{machine.name}]",
                        hasError=has_error, message=message, id=f"machine-healthcheck:{machine.ip}"))

    def _push_deploy_info(self, deploy: Deploy, message, has_error, checker=""):
        self._push(
            Item(country=deploy.machine.country,
                 name=f"⚙️ {deploy.name}-{deploy.machine.country} - [{_get_checker_desc(checker)}]",
                 hasError=has_error,
                 message=f"{message}\n\nМашина: {deploy.machine.ip} ({deploy.machine.name})",
                 id=f"deploy-healthcheck:{deploy.systemd_name}-{checker}"),
        )

    def _on_machine_healthcheck_bad(self, symptoms: set, machine: Machine):
        self._push_machine_info(machine,
                                message=f"Проблемы на {machine.ip}: {_get_symptoms_desc(symptoms)}.\n{_get_machine_msg(machine)}",
                                has_error=True)

    def _on_machine_healthcheck_updated(self, machine: Machine):
        self._push_machine_info(machine,
                                message=_get_machine_msg(machine),
                                has_error=False)

    def _on_deploy_healthcheck_warning(self, deploy: Deploy, healthcheck_result: HealthcheckResult):
        for w in healthcheck_result.get_warnings():
            checker: str = w['checker']
            output = w['output']
            output = output[output.index("warning:") + 8:].strip()
            if output and output != 'ok':
                self._push_deploy_info(deploy, message=output, has_error=True, checker=checker)

    def _on_healthcheck_normal(self, deploy: Deploy, data: dict):
        checker: str = data['checker']
        output = data['output']
        if (output and output not in ('healthcheck is not supported', 'db responded successfully',
                                      'db is not configured', 'null', 'warning:ok') and
                checker not in ('_check_redis', '_heartbeat', '_lifetime', '_check_failed')):
            self._push_deploy_info(deploy, message=output, has_error=False, checker=checker)

    # def _on_deploy_error_received(self, sender, data, project: HealthcheckResult):
    #     if project.time_treshold_min:
    #         msg = _retrieve_err_msg(data).strip()
    #         key = ("on_deploy_error_received:" +
    #                md5(f'{sender["systemd-unit"]}-{sender["machine-ip"]}-{sender['app-name']}{msg}'))
    #         last_time = self._last_times.get(key)
    #         nowtime = datetime.datetime.now()
    #         if last_time:
    #             if last_time and (nowtime - last_time < datetime.timedelta(minutes=project.time_treshold_min)):
    #                 return
    #         self._last_times[key] = nowtime
    #
    #     deploy = self.list_deploys_uc.find_by_unit(sender["systemd-unit"], sender["machine-ip"])
    #     deploy.name = sender['app-name']
    #     deploy.systemd_name = sender["systemd-unit"]
    #     deploy.prepare()
    #     self.send_to_deploy_team(
    #         subject=f"Деплой {deploy.get_name()} прислал отчет", deploy=deploy, message=_get_error_details(data),
    #         level=1,
    #     )

    def init(self, **kwargs):
        self._items: dict[int, Item] = {}
        self._deploy_sql_errors = defaultdict(lambda: defaultdict(dict))
        self._deploy_http_errors = defaultdict(lambda: defaultdict(dict))
        self._deploy_other_errors = defaultdict(lambda: defaultdict(dict))
        # self._test()
        add_event(self._on_deploy_error_received, EVENT_DEPLOY_ERRORS_RECEIVED)
        add_event(self._on_deploy_healthcheck_warning, EVENT_DEPLOY_HEALTHCHECK_WARNING_FIXED)
        add_event(self._on_deploy_healthcheck_warning, EVENT_DEPLOY_HEALTHCHECK_WARNING)
        add_event(self._on_machine_healthcheck_bad, EVENT_MACHINE_HEALTHCHECK_BAD)
        add_event(self._on_machine_healthcheck_updated, EVENT_MACHINE_HEALTHCHECK_UPDATED)
        add_event(self._on_machine_healthcheck_updated, EVENT_MACHINE_HEALTHCHECK_FIXED)
        add_event(self._on_deploy_healthcheck_bad, EVENT_DEPLOY_HEALTHCHECK_BAD)
        add_event(self._on_deploy_healthcheck_fixed, EVENT_DEPLOY_HEALTHCHECK_FIXED)
        add_event(self._on_healthcheck_normal, EVENT_DEPLOY_HEALTHCHECK_NORMAL)
        # add_event(self._on_deploy_action_finished, EVENT_DEPLOY_STOPPED)
        # add_event(self._on_deploy_action_finished, EVENT_DEPLOY_RESTARTED)
        # add_event(self._on_deploy_error_received, EVENT_DEPLOY_ERRORS_RECEIVED)
        # add_event(self._on_sentry_event_received, EVENT_SENTRY_EVENT)

