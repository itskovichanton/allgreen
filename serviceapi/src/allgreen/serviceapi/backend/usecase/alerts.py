import datetime
import json
import re

from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.redis_service import RedisService
from src.mybootstrap_core_itskovichanton.utils import trim_string, md5
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.allgreen.apis.alerts.alerts import Alerts, Alert

from src.allgreen.serviceapi.backend.apis.paas import PaaS
from src.allgreen.serviceapi.backend.entity.common import Deploy, HealthcheckResult, Machine, User
from src.allgreen.serviceapi.backend.usecase.healthcheck_settings import HealthcheckSettings
from src.allgreen.serviceapi.backend.usecase.deploy_actions import DEPLOY_ACTION_STATUS_STARTED, DEPLOY_ACTION_STATUS_DONE, \
    DEPLOY_ACTION_STATUS_FAILED, DEPLOY_ACTION_RESTART, DEPLOY_ACTION_STOP
from src.allgreen.serviceapi.backend.usecase.list_deploys import ListDeploysUseCase
from src.allgreen.serviceapi.backend.usecase.recommendations import _get_cpu_recommendations, _get_machine_resource_guttlers
from src.allgreen.serviceapi.common.events import EVENT_DEPLOY_HEALTHCHECK_BAD, EVENT_DEPLOY_RESTARTED, \
    EVENT_DEPLOY_STOPPED, EVENT_DEPLOY_HEALTHCHECK_FIXED, EVENT_MACHINE_HEALTHCHECK_BAD, \
    EVENT_MACHINE_HEALTHCHECK_FIXED, EVENT_DEPLOY_HEALTHCHECK_WARNING, add_event, EVENT_DEPLOY_ERRORS_RECEIVED, \
    EVENT_SENTRY_EVENT


def _get_status(status: str):
    if status == DEPLOY_ACTION_STATUS_STARTED:
        return "started"
    if status == DEPLOY_ACTION_STATUS_DONE:
        return "success"
    if status == DEPLOY_ACTION_STATUS_FAILED:
        return "failed"
    return status


def _get_action(action: str):
    if action == DEPLOY_ACTION_RESTART:
        return "restart"
    if action == DEPLOY_ACTION_STOP:
        return "stop"
    return action


def _get_machine_title(machine: Machine):
    return f"""
Machine:
ip = {machine.ip}
name = {machine.name}
description = {machine.description}
"""


def _get_machine_msg(machine: Machine):
    return f"""
Machine:
name = {machine.name}
description = {machine.description}
env = {machine.env}
available = {machine.info.available}
disk usage = {int(100 * machine.info.disk.used_perc()) if machine.info.disk else "none"}%
RAM usage = {int(100 * machine.info.ram.used_perc()) if machine.info.ram else "none"}%
CPU usage = {int(100 * machine.info.cpu.used_perc()) if machine.info.cpu else "none"}%
heaviest CPU process = {machine.info.cpu.stressing_process if machine.info.cpu else "none"},
connection test = {str(machine.info.connection_error) if machine.info.connection_error else "OK"}
"""


_default_recipients = [User(username="adminbot", id=-100, user_role="admin", name="adminbot")]


def _get_error_details(data):
    try:
        data.pop("t")
        data.get("request").pop("request_headers")
        data.get("response").pop("response_headers")
    except:
        ...
    return str(data)


def _get_recipients(recipients: list[User]):
    return [f"{tm.telegram_username or tm.name or tm.username} ({tm.user_role})" for tm in
            recipients] or _default_recipients


_U_ESCAPE = re.compile(r"\\u([0-9a-fA-F]{4})")


def _decode_u_escapes(text: str) -> str:
    if "\\u" not in text:
        return text
    return _U_ESCAPE.sub(lambda match: chr(int(match.group(1), 16)), text)


def _parse_json(text: str):
    stripped = text.strip()
    if not stripped or stripped[0] not in "{[":
        return None
    try:
        return json.loads(stripped)
    except Exception:
        decoded = _decode_u_escapes(stripped)
        if decoded == stripped:
            return None
        try:
            return json.loads(decoded)
        except Exception:
            return None


def _expand(value):
    if isinstance(value, str):
        nested = _parse_json(value)
        if isinstance(nested, (dict, list)):
            return _expand(nested)
        return _decode_u_escapes(value)
    if isinstance(value, list):
        return [_expand(item) for item in value]
    if isinstance(value, dict):
        return {
            (_expand(key) if isinstance(key, str) else key): _expand(item)
            for key, item in value.items()
        }
    return value


def _format_output(output) -> str:
    if isinstance(output, (dict, list)):
        data = output
    elif isinstance(output, str):
        data = _parse_json(output)
        if data is None:
            return _decode_u_escapes(output)
    else:
        return "" if output is None else _decode_u_escapes(str(output))
    return json.dumps(_expand(data), ensure_ascii=False, indent=2)


def _check_lines(checks) -> str:
    return "\n".join(
        f"Check: {item['checker']}\n\nResult:\n{_format_output(item.get('output'))}"
        for item in checks
    )


def _get_deploy_healthcheck_msg(healthcheck_result: HealthcheckResult):
    return _check_lines(healthcheck_result.get_fails())


def _get_deploy_healthcheck_warning(healthcheck_result: HealthcheckResult):
    return _check_lines(healthcheck_result.get_warnings())


def _sql_query(message):
    if isinstance(message, str):
        message = json.loads(message)
    if not isinstance(message, dict):
        return None
    query = message.get("query")
    if not isinstance(query, str) or not query.strip():
        return None
    if query.lstrip().startswith("{"):
        inner = json.loads(query)
        if isinstance(inner, dict) and isinstance(inner.get("query"), str):
            query = inner["query"]
    return query.strip()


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


_PUSH_INTERVAL = datetime.timedelta(minutes=5)
_DUTY_SAME = object()


@bean(enabled=("alerts.enabled", bool, False))
class Alerts:
    alerts: Alerts
    paas_api: PaaS
    list_deploys_uc: ListDeploysUseCase
    healthcheck_settings: HealthcheckSettings
    rds: RedisService
    logger_service: LoggerService

    def send_to_machine_team(self, subject, ip, message, thread=None, level=0):
        self.alerts.send(Alert(subject=subject,
                               ttl_sec=60,
                               key=f"machine-healthcheck:{ip}",
                               thread=thread,
                               level=level,
                               message=message,
                               recipients=_get_recipients(self.paas_api.get_machine_team(ip) or _default_recipients)),
                         )
        self._tell_duty(ip, subject, message)

    def _tell_duty(self, ip, subject, message):
        if not ip:
            return
        try:
            self.paas_api.notify_machine_duty(ip, subject, message)
        except Exception:
            self._logger.exception("duty message for %s was not delivered", ip)

    def send_to_deploy_team(self, subject, deploy: Deploy, message, level=1, duty_text=_DUTY_SAME):
        key = f"deploy-healthcheck:{deploy.machine.ip}:{deploy.systemd_name}:{md5(message)}"
        if not self._can_push(key):
            return
        teammates = self.paas_api.get_service_team(deploy.name) or _default_recipients
        machine_title = _get_machine_title(deploy.machine) if deploy.machine else ""
        subject_line = f"{subject} ({deploy.systemd_name})"
        report = f"Report:\n{trim_string(message, limit=2000)}\n{machine_title}".strip()
        self.alerts.send(Alert(subject=subject_line,
                               ttl_sec=60,
                               key=key,
                               level=level,
                               message=report,
                               thread=deploy.machine.category,
                               recipients=_get_recipients(teammates)),
                         )
        self._last_pushed_keys.set(key, datetime.datetime.now().isoformat())
        if duty_text is None:
            return
        if duty_text is _DUTY_SAME:
            self._tell_service(deploy, subject_line, report)
            return
        duty_report = f"Report:\n{trim_string(duty_text, limit=2000)}\n{machine_title}".strip()
        self._tell_service(deploy, subject_line, duty_report)

    def _check_muted(self, deploy: Deploy, item) -> bool:
        if not isinstance(item, dict):
            return False
        checker = item.get("checker")
        if not checker:
            return False
        machine = getattr(deploy, "machine", None)
        category = getattr(machine, "category", "") if machine is not None else ""
        return self.healthcheck_settings.checker_muted(
            getattr(deploy, "systemd_name", "") or "",
            getattr(deploy, "name", "") or "",
            category or "",
            checker,
        )

    def _duty_body(self, deploy: Deploy, checks, message):
        """Text for the duty officer. None means this update is only about muted checks."""
        checks = list(checks or [])
        if not checks:
            return message
        audible = [item for item in checks if not self._check_muted(deploy, item)]
        if not audible:
            return None
        if len(audible) == len(checks):
            return message
        return _check_lines(audible)

    def _tell_service(self, deploy: Deploy, subject, message):
        name = ""
        try:
            name = deploy.get_name()
        except Exception:
            name = getattr(deploy, "name", "") or ""
        machine = getattr(deploy, "machine", None)
        ip = getattr(machine, "ip", "") if machine is not None else ""
        try:
            self.paas_api.notify_service_duty(name, subject, message, [ip] if ip else [])
        except Exception:
            self._logger.exception("service duty message for %s was not delivered", name)

    def _notify_deploy_duty(self, deploy: Deploy, subject, message):
        machine = getattr(deploy, "machine", None)
        ip = getattr(machine, "ip", "") if machine is not None else ""
        unit = getattr(deploy, "systemd_name", "") or ""
        key = f"deploy-duty:{ip}:{unit}:{md5(message)}"
        if not self._can_push(key):
            return
        subject_line = f"{subject} ({unit})" if unit else subject
        machine_title = _get_machine_title(machine) if machine else ""
        report = f"Report:\n{trim_string(message, limit=2000)}\n{machine_title}".strip()
        self._tell_service(deploy, subject_line, report)
        self._last_pushed_keys.set(key, datetime.datetime.now().isoformat())

    def _can_push(self, key: str) -> bool:
        last = self._last_pushed_keys.get(key)
        if not last:
            return True
        return datetime.datetime.now() - datetime.datetime.fromisoformat(last) >= _PUSH_INTERVAL

    def _seen_recently(self, key: str, interval: datetime.timedelta) -> bool:
        now = datetime.datetime.now()
        last = self._last_times.get(key)
        if last and now - last < interval:
            return True
        self._last_times[key] = now
        return False

    def _on_healthcheck_bad(self, deploy: Deploy, healthcheck_result: HealthcheckResult):
        fails = healthcheck_result.get_fails()
        message = _check_lines(fails)
        duty_text = self._duty_body(deploy, fails, message)
        self.send_to_deploy_team(
            subject=f"Deploy '{deploy.get_name()}' healthcheck reported poor health",
            message=message,
            deploy=deploy,
            level=1,
            duty_text=duty_text,
        )

    def _on_healthcheck_fixed(self, deploy: Deploy, healthcheck_result: HealthcheckResult):
        fails = healthcheck_result.get_fails()
        message = _check_lines(fails)
        duty_text = self._duty_body(deploy, fails, message)
        self.send_to_deploy_team(
            subject=f"Healthcheck recovered for deploy '{deploy.get_name()}'",
            message=message,
            deploy=deploy,
            level=1,
            duty_text=duty_text,
        )

    def _on_deploy_action_finished(self, deploy: Deploy, action: str, machine: Machine | str, status: str, err=None,
                                   actor=None, reason=None):
        who = f"\nBy: {actor}" if actor else ""
        why = f"\nReason: {reason}" if reason else ""
        self.send_to_deploy_team(subject=f"Action '{_get_action(action)}' on deploy '{deploy.get_name()}'",
                                 message=f"Action status: {_get_status(status)}\nError: {err}{who}{why}\n\nMachine: {machine.ip}",
                                 deploy=deploy,
                                 level=1)

    def _on_machine_healthcheck_bad(self, symptoms: set, machine: Machine):
        subject = f"Machine {machine.ip} healthcheck reported poor health"
        message = (f"Symptoms: {symptoms}\n"
                   f"{_get_machine_msg(machine)}\n"
                   f"{_get_cpu_recommendations(machine.info.cpu.full_info if machine.info.cpu else None)}\n\n"
                   f"{_get_machine_resource_guttlers(machine.info.guttlers) if machine.info else None}\n")
        if self.enabled:
            self.send_to_machine_team(subject=subject, thread=machine.category, message=message, ip=machine.ip, level=1)
        else:
            self._tell_duty(machine.ip, subject, message)

    def _on_machine_healthcheck_fixed(self, machine: Machine):
        subject = f"Machine {machine.ip} healthcheck returned to normal"
        message = _get_machine_msg(machine)
        if self.enabled:
            self.send_to_machine_team(subject=subject, thread=machine.category, message=message, ip=machine.ip, level=1)
        else:
            self._tell_duty(machine.ip, subject, message)

    def _on_deploy_healthcheck_warning(self, deploy: Deploy, healthcheck_result: HealthcheckResult):
        warnings = healthcheck_result.get_warnings()
        message = _check_lines(warnings)
        duty_text = self._duty_body(deploy, warnings, message)
        subject = f"Deploy '{deploy.get_name()}' reported a warning"
        if self.enabled:
            self.send_to_deploy_team(subject=subject, message=message, deploy=deploy, level=1, duty_text=duty_text)
            return
        if duty_text is not None:
            self._notify_deploy_duty(deploy, subject, duty_text)

    def _on_deploy_error_received(self, sender, data, project: HealthcheckResult):
        try:
            q = _sql_query(data.get("message"))
        except Exception:
            q = None
        if q and self._seen_recently(f"sql-query:{q}", _PUSH_INTERVAL):
            return

        msg = _retrieve_err_msg(data).strip()
        key = ("on_deploy_error_received:" +
               (f'{sender["systemd-unit"]}-{sender["machine-ip"]}-{sender["app-name"]}-{msg}'))
        last_time = self._last_times.get(key)
        nowtime = datetime.datetime.now()
        if last_time and project.time_treshold_min and (
                nowtime - last_time < datetime.timedelta(minutes=project.time_treshold_min)):
            return
        self._last_times[key] = nowtime

        deploy = self.list_deploys_uc.find_by_unit(sender["systemd-unit"], sender["machine-ip"], light=True)
        deploy.name = sender['app-name']
        deploy.prepare()
        subject = f"Deploy {deploy.get_name()} sent a report"
        message = _get_error_details(data)
        if self.enabled:
            self.send_to_deploy_team(subject=subject, deploy=deploy, message=message, level=1)
            return
        self._notify_deploy_duty(deploy, subject, message)

    def _on_sentry_event_received(self, data):
        print(data)
        # self.send_to_deploy_team(
        #     subject=f"Deploy {deploy.get_name()} sent a report", deploy=deploy,
        #     message=_get_error_details(data),
        #     level=1,
        # )

    def init(self, **kwargs):
        self._logger = self.logger_service.get_file_logger("alerts")
        self._last_times = {}
        self._last_pushed_keys = self.rds.make_map(
            value_class=str, hname="alert_last_pushed", deserializer=lambda _vc, value: value,
        )
        add_event(self._on_deploy_healthcheck_warning, EVENT_DEPLOY_HEALTHCHECK_WARNING)
        add_event(self._on_machine_healthcheck_bad, EVENT_MACHINE_HEALTHCHECK_BAD)
        add_event(self._on_machine_healthcheck_fixed, EVENT_MACHINE_HEALTHCHECK_FIXED)
        add_event(self._on_healthcheck_bad, EVENT_DEPLOY_HEALTHCHECK_BAD)
        add_event(self._on_healthcheck_fixed, EVENT_DEPLOY_HEALTHCHECK_FIXED)
        add_event(self._on_deploy_action_finished, EVENT_DEPLOY_STOPPED)
        add_event(self._on_deploy_action_finished, EVENT_DEPLOY_RESTARTED)
        add_event(self._on_deploy_error_received, EVENT_DEPLOY_ERRORS_RECEIVED)
        add_event(self._on_sentry_event_received, EVENT_SENTRY_EVENT)
