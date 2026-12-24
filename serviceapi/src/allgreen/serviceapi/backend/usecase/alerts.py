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
from src.allgreen.serviceapi.backend.usecase.logger_cards import is_logger_idle_checker, logger_idle_problems
from src.allgreen.serviceapi.backend.usecase.deploy_actions import DEPLOY_ACTION_STATUS_STARTED, DEPLOY_ACTION_STATUS_DONE, \
    DEPLOY_ACTION_STATUS_FAILED, DEPLOY_ACTION_RESTART, DEPLOY_ACTION_STOP, DEPLOY_ACTION_START
from src.allgreen.serviceapi.backend.usecase.list_deploys import ListDeploysUseCase
from src.allgreen.serviceapi.backend.usecase.recommendations import _get_cpu_recommendations, _get_machine_resource_guttlers
from src.allgreen.serviceapi.common.events import EVENT_DEPLOY_HEALTHCHECK_BAD, EVENT_DEPLOY_RESTARTED, \
    EVENT_DEPLOY_STOPPED, EVENT_DEPLOY_STARTED, EVENT_DEPLOY_HEALTHCHECK_FIXED, EVENT_MACHINE_HEALTHCHECK_BAD, \
    EVENT_MACHINE_HEALTHCHECK_FIXED, EVENT_DEPLOY_HEALTHCHECK_WARNING, add_event, EVENT_DEPLOY_ERRORS_RECEIVED, \
    EVENT_SENTRY_EVENT, EVENT_DEPLOY_HEALTHCHECK_COMPLETED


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
    if action == DEPLOY_ACTION_START:
        return "start"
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


_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_ACRONYMS = {"http": "HTTP", "sql": "SQL", "cbr": "CBR", "db": "DB", "api": "API"}
_SMALL_WORDS = {"by", "of", "the", "a"}
_CHECK_TITLES = {
    "_important_moments": "Important moments",
    "_db_stats_warning": "DB",
    "_server_stats_warning": "HTTP responses",
    "_outcoming_requests_stats_warning": "Outgoing HTTP requests",
    "_check_db": "DB",
    "_outcoming_requests_stats": "Outgoing HTTP requests",
    "_check_redis": "Redis",
    "_server_stats": "HTTP responses",
    "_cert_expiration": "Certificate expiration",
}
_VERDICT_MARK = {
    "Warning": "⚠️",
    "Poor health": "🔴",
    "Recovered": "✅",
}
_SECTION_MARK = {
    "Important moments": "📌",
    "DB": "🗄️",
    "HTTP responses": "📊",
    "Outgoing HTTP requests": "🌐",
    "Redis": "🟥",
    "Certificate expiration": "🔒",
}
_BUCKET_MARK = {
    "Overdue": "🔴",
    "Fresh": "🟢",
}
_NO_NEW_SEND = re.compile(
    r"no new send by (?P<due>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)"
    r"(?: \(last at (?P<last>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)\))?",
    re.IGNORECASE,
)


def _plain_output(output) -> str:
    if isinstance(output, (dict, list)):
        return json.dumps(output, ensure_ascii=False)
    if output is None:
        return ""
    text = _decode_u_escapes(str(output)).strip()
    if text.lower().startswith("warning:"):
        text = text[8:].strip()
    return text


def _payload(output):
    if isinstance(output, (dict, list)):
        return _expand(output)
    text = _plain_output(output)
    parsed = _parse_json(text)
    return _expand(parsed) if isinstance(parsed, (dict, list)) else None


def _short_when(value: str) -> str:
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})", str(value or "").strip())
    if not match:
        return str(value or "").strip()
    month = int(match.group(2))
    if month < 1 or month > 12:
        return str(value).strip()
    return f"{int(match.group(3))} {_MONTHS[month - 1]} {match.group(4)}:{match.group(5)}"


def _span_minutes(total: int) -> str:
    total = max(0, int(total))
    hours, minutes = divmod(total, 60)
    if hours and minutes:
        return f"{hours} h {minutes} min"
    if hours:
        return f"{hours} h"
    if minutes:
        return f"{minutes} min"
    return "less than a minute"


def _span_ms(value) -> str:
    return _span_minutes(round(float(value) / 60000))


def _span_sec(value) -> str:
    return _span_minutes(round(float(value) / 60))


def _label_word(token: str, first: bool) -> str:
    low = token.lower()
    if low in _ACRONYMS:
        return _ACRONYMS[low]
    if not first and low in _SMALL_WORDS:
        return low
    return token[:1].upper() + token[1:] if token else token


def _channel_label(name: str) -> str:
    words = []
    first = True
    for token in re.split(r"[_\s]+", str(name or "").strip()):
        if not token:
            continue
        words.append("-".join(_label_word(part, first and not index) for index, part in enumerate(token.split("-"))))
        first = False
    return " ".join(words) or str(name or "").strip()


def _disable_label(title: str) -> str:
    if title == "Important moments":
        return "Disable moments"
    if str(title or "").startswith("Logger"):
        return "Disable idle loggers"
    return f"Disable {title}" if title else "Disable"


def _check_title(checker: str) -> str:
    if checker in _CHECK_TITLES:
        return _CHECK_TITLES[checker]
    name = str(checker or "").strip().lstrip("_").replace("_", " ")
    return name[:1].upper() + name[1:] if name else "Check"


def _marked(mark: str, text: str) -> str:
    body = str(text or "").strip()
    return f"{mark} {body}" if body else mark


def _section_mark(title: str) -> str:
    if str(title or "").startswith("Logger"):
        return "💤"
    return _SECTION_MARK.get(title, "⚙️")


def _moment_lines(bucket: str, key, value) -> list[str]:
    key_text = str(key or "").strip()
    value_text = value.strip() if isinstance(value, str) else ""
    title = value_text or key_text
    if value_text and (key_text.startswith(value_text) or value_text.startswith(key_text)):
        title = value_text if len(value_text) <= len(key_text) else key_text
    found = _NO_NEW_SEND.search(key_text) or _NO_NEW_SEND.search(value_text)
    lines = [_marked(_BUCKET_MARK.get(bucket, "▫️"), f"{bucket}: {title}")]
    if found:
        lines.append(f"   ⏳ no new send by {_short_when(found.group('due'))}")
        if found.group("last"):
            lines.append(f"   📤 last send {_short_when(found.group('last'))}")
        return lines
    if value_text and value_text != title and value_text not in title and title not in value_text:
        lines.append(f"   {value_text}")
    elif not value_text and key_text and key_text != title:
        lines.append(f"   {key_text}")
    return lines


def _duty_moments(data: dict) -> str:
    blocks = []
    for bucket in ("Overdue", "Fresh"):
        value = data.get(bucket)
        if value in (None, 0, "0", [], {}):
            continue
        if isinstance(value, list):
            for entry in value:
                if isinstance(entry, dict):
                    for key, item in entry.items():
                        blocks.append("\n".join(_moment_lines(bucket, key, item)))
                elif str(entry or "").strip():
                    blocks.append(_marked(_BUCKET_MARK.get(bucket, "▫️"), f"{bucket}: {str(entry).strip()}"))
            continue
        if isinstance(value, (int, float)) and value:
            blocks.append(_marked(_BUCKET_MARK.get(bucket, "▫️"), f"{bucket}: {value}"))
        elif isinstance(value, str) and value.strip():
            blocks.append(_marked(_BUCKET_MARK.get(bucket, "▫️"), f"{bucket}: {value.strip()}"))
    return "\n".join(blocks)


def _duty_idle_section(items: list) -> str:
    rows = []
    limits = set()
    for item in items:
        output = item.get("output")
        payload = _payload(output)
        problems = logger_idle_problems(payload if isinstance(payload, dict) else output)
        if not problems and isinstance(payload, dict):
            problems = [(name, row) for name, row in payload.items() if isinstance(row, dict)]
        for channel, row in problems:
            if isinstance(row, dict) and isinstance(row.get("limit_sec"), (int, float)):
                limits.add(int(row["limit_sec"]))
            if isinstance(row, dict) and isinstance(row.get("idle_ms"), (int, float)):
                rows.append(_marked("⏱️", f"{_channel_label(channel)} — {_span_ms(row['idle_ms'])}"))
            else:
                rows.append(_marked("⏱️", _channel_label(channel)))
    if not rows:
        return ""
    if len(limits) == 1:
        title = f"Loggers idle, longer than {_span_sec(next(iter(limits)))}"
        if len(rows) == 1:
            title = title.replace("Loggers", "Logger", 1)
    else:
        title = "Loggers idle"
    return _marked(_section_mark(title), title) + "\n" + "\n".join(rows)


def _duty_check_section(item: dict) -> str:
    checker = str(item.get("checker") or "")
    if is_logger_idle_checker(checker):
        return ""
    payload = _payload(item.get("output"))
    title = _marked(_section_mark(_check_title(checker)), _check_title(checker))
    if checker == "_important_moments" and isinstance(payload, dict):
        body = _duty_moments(payload)
        return f"{title}\n{body}" if body else ""
    if isinstance(payload, (dict, list)):
        return title + "\n" + json.dumps(payload, ensure_ascii=False, indent=2)
    text = _plain_output(item.get("output"))
    if not text or text.lower() in {"ok", "warning:ok"}:
        return ""
    return f"{title}\n{text}"


def _duty_machine_line(machine) -> str:
    if machine is None:
        return ""
    parts = []
    for value in (getattr(machine, "name", None), getattr(machine, "ip", None), getattr(machine, "description", None)):
        text = str(value or "").strip()
        if text and text not in parts:
            parts.append(text)
    return " · ".join(parts)


def _duty_slot(deploy) -> str:
    machine = getattr(deploy, "machine", None)
    ip = str(getattr(machine, "ip", "") or "").strip()
    try:
        name = deploy.get_name()
    except Exception:
        name = getattr(deploy, "name", "") or "service"
    return f"{ip}:{name or 'service'}"


def _duty_header(verdict: str, deploy) -> str:
    try:
        name = deploy.get_name()
    except Exception:
        name = getattr(deploy, "name", "") or "service"
    lines = [_marked(_VERDICT_MARK.get(verdict, "ℹ️"), f"{verdict} · {name}")]
    machine = _duty_machine_line(getattr(deploy, "machine", None))
    if machine:
        lines.append(_marked("🖥️", machine))
    return "\n".join(lines).strip()


def _duty_sections(checks) -> list[dict]:
    sections = []
    idle = []
    idle_checkers = []
    for item in checks or []:
        if not isinstance(item, dict):
            continue
        checker = str(item.get("checker") or "").strip()
        if is_logger_idle_checker(checker):
            idle.append(item)
            if checker and checker not in idle_checkers:
                idle_checkers.append(checker)
            continue
        text = _duty_check_section(item)
        if not text:
            continue
        title = _check_title(checker)
        sections.append({
            "id": checker or title,
            "label": _disable_label(title),
            "checkers": [checker] if checker else [],
            "text": text,
        })
    idle_text = _duty_idle_section(idle)
    if idle_text:
        sections.append({
            "id": "loggers",
            "label": "Disable idle loggers",
            "checkers": idle_checkers or ["_logger_idle"],
            "text": idle_text,
        })
    return sections


_TAKE_VERDICTS = {"Poor health", "Warning"}


def _duty_card(verdict: str, deploy, checks) -> dict:
    """Private duty card. Sections become Disable buttons; the header stays either way."""
    machine = getattr(deploy, "machine", None)
    header = _duty_header(verdict, deploy)
    sections = _duty_sections(checks)
    text = header
    if sections:
        text = header + "\n\n" + "\n\n".join(item["text"] for item in sections)
    card = {
        "key": _duty_slot(deploy),
        "header": header,
        "text": text.strip(),
        "sections": sections,
        "service": str(getattr(deploy, "name", "") or "").strip().lower(),
        "unit": str(getattr(deploy, "systemd_name", "") or "").strip(),
        "category": str(getattr(machine, "category", "") or "").strip().lower(),
    }
    if verdict in _TAKE_VERDICTS:
        card["take"] = {"key": f"health:{_duty_slot(deploy)}"}
    return card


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

    def send_to_machine_team(self, subject, ip, message, thread=None, level=0, problem=False):
        # One Telegram message per machine. Later poor-health and recovery reports
        # edit that message. A short ttl used to delete it, and a failed delete
        # left the old copy while the next report posted a new one.
        self.alerts.send(Alert(subject=subject,
                               ttl_sec=30 * 24 * 3600,
                               key=f"machine-healthcheck:{ip}",
                               thread=thread,
                               level=level,
                               message=message,
                               recipients=_get_recipients(self.paas_api.get_machine_team(ip) or _default_recipients)),
                         )
        self._tell_duty(ip, subject, message, problem)

    def _tell_duty(self, ip, subject, message, problem=False):
        """A machine health problem is one keyed private message per machine, with Take."""
        if not ip:
            return
        try:
            take = {"key": f"machine:{ip}"} if problem else None
            self.paas_api.notify_machine_duty(ip, subject, message, take=take)
        except Exception:
            self._logger.exception("duty message for %s was not delivered", ip)

    def send_to_deploy_team(self, subject, deploy: Deploy, message, level=1, duty_text=_DUTY_SAME):
        key = f"deploy-healthcheck:{deploy.machine.ip}:{deploy.systemd_name}:{md5(message)}"
        push = self._can_push(key)
        machine_title = _get_machine_title(deploy.machine) if deploy.machine else ""
        subject_line = f"{subject} ({deploy.systemd_name})"
        report = f"Report:\n{trim_string(message, limit=2000)}\n{machine_title}".strip()
        if push:
            teammates = self.paas_api.get_service_team(deploy.name) or _default_recipients
            self.alerts.send(Alert(subject=subject_line,
                                   ttl_sec=60,
                                   key=key,
                                   level=level,
                                   message=report,
                                   thread=deploy.machine.category,
                                   recipients=_get_recipients(teammates)),
                             )
            self._last_pushed_keys.set(key, datetime.datetime.now().isoformat())
        self._send_duty_copy(deploy, subject_line, report, duty_text, push)

    def _send_duty_copy(self, deploy: Deploy, subject_line: str, report: str, duty_text, push: bool):
        if isinstance(duty_text, dict):
            self._tell_service_card(deploy, duty_text)
            return
        if not push or duty_text is None:
            return
        if duty_text is _DUTY_SAME:
            self._tell_service(deploy, subject_line, report)
            return
        self._tell_service(deploy, "", trim_string(str(duty_text), limit=2500))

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

    def _duty_health_text(self, verdict: str, deploy: Deploy, checks) -> dict | None:
        """Living private card. A dismiss card means every check in this update is muted."""
        rows = [item for item in (checks or []) if isinstance(item, dict)]
        if not rows:
            return _duty_card(verdict, deploy, [])
        audible = [item for item in rows if not self._check_muted(deploy, item)]
        if not audible:
            return {"dismiss": True, "key": _duty_slot(deploy)}
        return _duty_card(verdict, deploy, audible)

    def _tell_service_card(self, deploy: Deploy, card: dict):
        if not isinstance(card, dict) or not card.get("key"):
            return
        try:
            name = deploy.get_name()
        except Exception:
            name = getattr(deploy, "name", "") or ""
        machine = getattr(deploy, "machine", None)
        ip = getattr(machine, "ip", "") if machine is not None else ""
        try:
            self.paas_api.notify_service_duty(
                name, "", str(card.get("text") or ""), [ip] if ip else [], card=card,
            )
        except Exception:
            self._logger.exception("service duty card for %s was not delivered", name)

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
        self.send_to_deploy_team(
            subject=f"Deploy '{deploy.get_name()}' healthcheck reported poor health",
            message=message,
            deploy=deploy,
            level=1,
            duty_text=None,
        )

    def _on_healthcheck_fixed(self, deploy: Deploy, healthcheck_result: HealthcheckResult):
        fails = healthcheck_result.get_fails()
        message = _check_lines(fails)
        self.send_to_deploy_team(
            subject=f"Healthcheck recovered for deploy '{deploy.get_name()}'",
            message=message,
            deploy=deploy,
            level=1,
            duty_text=self._duty_health_text("Recovered", deploy, fails),
        )

    def _on_deploy_action_finished(self, deploy: Deploy, action: str, machine: Machine | str, status: str, err=None,
                                   actor=None, reason=None, **_):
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
            self.send_to_machine_team(subject=subject, thread=machine.category, message=message, ip=machine.ip,
                                      level=1, problem=True)
        else:
            self._tell_duty(machine.ip, subject, message, problem=True)

    def _on_machine_healthcheck_fixed(self, machine: Machine):
        subject = f"Machine {machine.ip} healthcheck returned to normal"
        message = _get_machine_msg(machine)
        if self.enabled:
            self.send_to_machine_team(subject=subject, thread=machine.category, message=message, ip=machine.ip, level=1)
        else:
            self._tell_duty(machine.ip, subject, message)

    def _on_deploy_healthcheck_warning(self, deploy: Deploy, healthcheck_result: HealthcheckResult):
        if not self.enabled:
            return
        warnings = healthcheck_result.get_warnings() or []
        if not self.healthcheck_settings.logger_idle_enabled():
            warnings = [
                item for item in warnings
                if not is_logger_idle_checker(str(item.get("checker") or ""))
            ]
        if not warnings:
            return
        self.send_to_deploy_team(
            subject=f"Deploy '{deploy.get_name()}' reported a warning",
            message=_check_lines(warnings),
            deploy=deploy,
            level=1,
            duty_text=None,
        )

    def _on_healthcheck_completed(self, healthcheck_result: HealthcheckResult, deploy: Deploy):
        """Refresh the private card on every pass that still reports a problem."""
        if deploy is None or healthcheck_result is None:
            return
        try:
            fails = healthcheck_result.get_fails() or []
            warnings = healthcheck_result.get_warnings() or []
        except Exception:
            self._logger.exception("duty card for a completed healthcheck was skipped")
            return
        if not fails and not warnings:
            return
        verdict = "Poor health" if fails else "Warning"
        card = self._duty_health_text(verdict, deploy, list(fails) + list(warnings))
        if card:
            self._tell_service_card(deploy, card)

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
        add_event(self._on_healthcheck_completed, EVENT_DEPLOY_HEALTHCHECK_COMPLETED)
        add_event(self._on_deploy_action_finished, EVENT_DEPLOY_STOPPED)
        add_event(self._on_deploy_action_finished, EVENT_DEPLOY_RESTARTED)
        add_event(self._on_deploy_action_finished, EVENT_DEPLOY_STARTED)
        add_event(self._on_deploy_error_received, EVENT_DEPLOY_ERRORS_RECEIVED)
        add_event(self._on_sentry_event_received, EVENT_SENTRY_EVENT)
