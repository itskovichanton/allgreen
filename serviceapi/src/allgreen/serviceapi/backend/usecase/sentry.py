import hashlib
import json
import time
import traceback
import uuid
from dataclasses import dataclass, field

import requests
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.utils import get_url_path
from src.mybootstrap_ioc_itskovichanton.config import ConfigService
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.serviceapi.backend.entity.common import HealthcheckResult, Deploy
from src.allgreen.serviceapi.common.events import add_event, EVENT_DEPLOY_ERRORS_RECEIVED, \
    event_bus, EVENT_SENTRY_EVENT, EVENT_DEPLOY_HEALTHCHECK_COMPLETED

_GLITCHTIP_NAME_MAX = 64
_GLITCHTIP_SLUG_MAX = 50


def _slugify(value: str) -> str:
    return "".join(ch for ch in value.lower() if ch.isalnum() or ch in "_-")


def _glitchtip_project_name(service_name: str) -> str:
    """GlitchTip project name. Long systemd names do not fit the slug (50),
    so the tail is replaced with a stable hash so different services do not collide."""
    slug = _slugify(service_name)
    if len(service_name) <= _GLITCHTIP_NAME_MAX and len(slug) <= _GLITCHTIP_SLUG_MAX:
        return service_name
    digest = hashlib.md5(service_name.encode()).hexdigest()[:8]
    prefix = slug[:_GLITCHTIP_SLUG_MAX - 9].rstrip("_-")
    return f"{prefix}_{digest}"


@dataclass
class _Auth:
    email: str = 'a.itskovich@example.com'
    password: str = 'antonanton92559255'


@dataclass
class _Config:
    host: str = ""
    port: str = "8000"
    tls: bool = False
    organization: str = "MyCompany"
    team: str = "py-dev"
    auth: _Auth = field(default_factory=_Auth)

    # http://<sentryid>@<host>:<port>/<proj>
    def get_api_url(self, project_id, key):
        scheme = "https" if self.tls else "http"
        return f"{scheme}://{key}@{self.host}:{self.port}/api/{project_id}/store/"

    def base_url(self):
        scheme = "https" if self.tls else "http"
        return f"{scheme}://{self.host}:{self.port}"


@bean(cfg=("sentry", _Config, _Config()))
class SentryProcessorUseCase:
    logger_service: LoggerService
    config_service: ConfigService

    def _on_healthcheck_completed_event_received(self, hc: HealthcheckResult, deploy: Deploy):
        if not hc:
            return
        service_name = deploy.name or hc.service_name or getattr(deploy, "service_name", None) or getattr(deploy,
                                                                                                          "systemd_name",
                                                                                                          None)
        if not service_name:
            return
        if not hc.service_name:
            hc.service_name = service_name
        if hc.sentry_project_id and hc.sentry_key:
            return
        previous = getattr(deploy, "healthcheck_result", None) if deploy else None
        if previous and previous.sentry_project_id and previous.sentry_key:
            hc.sentry_project_id = previous.sentry_project_id
            hc.sentry_key = previous.sentry_key
            return
        if not (self.cfg.host or "").strip():
            return

        project_id, sentry_key = self._ensure_glitchtip_project(service_name)
        hc.sentry_project_id = project_id
        hc.sentry_key = sentry_key

    def _match_slug(self, items, wanted: str):
        wanted = (wanted or "").strip().lower()
        for item in items or []:
            if (item.get("slug") or "").lower() == wanted or (item.get("name") or "").lower() == wanted:
                return item.get("slug")
        return None

    def _as_list(self, payload):
        if isinstance(payload, dict):
            return payload.get("results") or []
        return payload or []

    def _glitchtip_org_team(self, session) -> tuple[str, str]:
        resolved = getattr(self, "_glitchtip_slugs", None)
        if resolved:
            return resolved
        base = self.cfg.base_url()
        orgs = self._as_list(session.get(f"{base}/api/0/organizations/", timeout=20).json())
        org = self._match_slug(orgs, self.cfg.organization)
        if not org:
            raise Exception(f"GlitchTip organization '{self.cfg.organization}' not found")
        teams = self._as_list(session.get(f"{base}/api/0/organizations/{org}/teams/", timeout=20).json())
        team = self._match_slug(teams, self.cfg.team)
        if not team:
            raise Exception(f"GlitchTip team '{self.cfg.team}' not found in '{org}'")
        self._glitchtip_slugs = (org, team)
        return org, team

    def _ensure_glitchtip_project(self, service_name: str) -> tuple[int, str]:
        name = _glitchtip_project_name(service_name)
        slug = _slugify(name)[:_GLITCHTIP_SLUG_MAX]
        session = self._glitchtip_api()
        base = self.cfg.base_url()
        org, team = self._glitchtip_org_team(session)
        existing = session.get(f"{base}/api/0/projects/{org}/{slug}/", timeout=20)
        if existing.status_code == 200:
            project = existing.json()
        else:
            self._refresh_csrf(session)
            created = session.post(
                f"{base}/api/0/teams/{org}/{team}/projects/",
                json={"name": name, "platform": "python"},
                timeout=20,
            )
            if created.status_code == 201:
                project = created.json()
            elif created.status_code == 400:
                again = session.get(f"{base}/api/0/projects/{org}/{slug}/", timeout=20)
                if again.status_code != 200:
                    raise Exception(
                        f"GlitchTip did not create project '{name}': {created.status_code} {created.text[:300]}")
                project = again.json()
            else:
                raise Exception(
                    f"GlitchTip did not create project '{name}': {created.status_code} {created.text[:300]}")

        slug = project.get("slug") or slug
        keys_response = session.get(f"{base}/api/0/projects/{org}/{slug}/keys/", timeout=20)
        if keys_response.status_code != 200:
            raise Exception(
                f"GlitchTip did not return project key '{name}': {keys_response.status_code} {keys_response.text[:300]}")
        keys = keys_response.json()
        if isinstance(keys, dict):
            keys = keys.get("results") or []
        if not keys:
            self._refresh_csrf(session)
            made = session.post(f"{base}/api/0/projects/{org}/{slug}/keys/", json={"name": name}, timeout=20)
            if made.status_code not in (200, 201):
                raise Exception(f"GlitchTip did not create project key '{name}': {made.status_code} {made.text[:300]}")
            keys = [made.json()]

        key = keys[0]
        dsn = (key.get("dsn") or {}).get("public") or ""
        sentry_key = ""
        if "://" in dsn and "@" in dsn:
            sentry_key = dsn.split("://", 1)[1].split("@", 1)[0]
        if not sentry_key:
            sentry_key = str(key.get("public") or "").replace("-", "")
        project_id = int(key.get("projectID") or key.get("projectId") or project["id"])
        return project_id, sentry_key

    def _glitchtip_api(self) -> requests.Session:
        session = getattr(self, "_glitchtip_session", None)
        if session is not None:
            return session
        auth = self.cfg.auth
        if not auth or not auth.email or not auth.password:
            raise Exception(
                "Set sentry.auth.email and sentry.auth.password to create a GlitchTip project")
        base = self.cfg.base_url()
        session = self.logger_service.get_logged_session("sentry")
        session.get(f"{base}/_allauth/browser/v1/config", timeout=20)
        self._refresh_csrf(session)
        response = session.post(
            f"{base}/_allauth/browser/v1/auth/login",
            json={"email": auth.email, "password": auth.password},
            timeout=20,
        )
        if response.status_code not in (200, 201):
            raise Exception(f"GlitchTip login failed: {response.status_code} {response.text[:300]}")
        self._refresh_csrf(session)
        self._glitchtip_session = session
        return session

    def _refresh_csrf(self, session: requests.Session):
        token = session.cookies.get("csrftoken")
        if token:
            session.headers["X-CSRFToken"] = token
        session.headers["Referer"] = self.cfg.base_url() + "/"

    def process_webhook(self, data: dict):
        event_bus.emit(EVENT_SENTRY_EVENT, data)

    def _on_deploy_error_received(self, sender, data, project: HealthcheckResult):
        if not (project.sentry_project_id and project.sentry_key):
            return
        project = (project.sentry_project_id, project.sentry_key)
        if "response" in data:
            self._send_server_error(project, data)
        else:
            subject = data.get("subject")
            if subject and ("SQL" in subject):
                self._send_sql_error(project, data)
            else:
                self._send_simple_event(project, data)

    def init(self, **kwargs):
        self._session = self.logger_service.get_logged_session("sentry")
        add_event(self._on_deploy_error_received, EVENT_DEPLOY_ERRORS_RECEIVED)
        add_event(self._on_sentry_event_received, EVENT_SENTRY_EVENT)
        add_event(self._on_healthcheck_completed_event_received, EVENT_DEPLOY_HEALTHCHECK_COMPLETED)

    def _on_sentry_event_received(self, data):
        print(data)

    def _send_server_error(self, project, data):
        def prepare(e):
            resp = data.get("response")
            raw_body = resp.get("body", "")
            headers = resp.get("response_headers", {})
            status = resp.get("response_code", 0)
            url = get_url_path(data.get("url"))

            # Try to parse error.message and error.details
            try:
                parsed = json.loads(raw_body)
                err = parsed.get("error", {})
                message = (err.get("message") or f"Server error {status}") + f" on {url}"
                details = err.get("details", "")
            except Exception:
                message = f"Server error {status} on {url}"
                details = raw_body

            # Mimic an exception for GlitchTip
            exc_type = "HTTP error"
            exc_value = message

            # Turn server traceback into Sentry frames
            frames = []
            for line in details.splitlines():
                line = line.strip()
                if line.startswith("File ") and ", line" in line:
                    try:
                        part1 = line.split('"')
                        filename = part1[1]
                        after = part1[2]
                        lineno = int(after.split("line")[1].split(",")[0])
                        frames.append({
                            "filename": filename,
                            "lineno": lineno,
                            "function": "server",
                            "context_line": line
                        })
                    except Exception:
                        pass

            if not frames:
                frames = [
                    {
                        "filename": "server",
                        "lineno": 0,
                        "function": "unknown",
                        "context_line": details.strip()[:200]
                    }
                ]

            e["exception"] = {
                "values": [
                    {
                        "type": exc_type,
                        "value": exc_value,
                        "stacktrace": {"frames": frames}
                    }
                ]
            }
            e["extra"] = {
                "status_code": status,
                "elapsed_ms": resp.get("elapsed_ms"),
                "headers": headers,
                "url": url,
                "request": data.get("request"),
                "raw_body": raw_body[:2000]
            }

        return self._send_event(project, prepare)

    def _send_sql_error(self, project, data):
        def prepare(e):
            p = json.loads(data.get("message"))
            e["message"] = p["error"]
            e["exception"] = {
                "values": [
                    {
                        "type": f"SQL error",
                        "value": p["query"],
                    }
                ]
            }
            e["extra"] = {
                "parameters": p["parameters"],
            }

        return self._send_event(project, prepare)

    def _send_simple_event(self, project, message):
        def prepare(e):
            e["message"] = message

        return self._send_event(project, prepare)

    def _send_event(self, project, preprocessing):
        event = {
            "event_id": uuid.uuid4().hex,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "platform": "python",
            "level": "error",
        }
        preprocessing(event)
        headers = {
            "Content-Type": "application/json",
            "X-Sentry-Auth": (
                "Sentry sentry_version=7, "
                f"sentry_key={project[1]}, "
                f"sentry_client={self.config_service.app_name()}"
            ),
        }
        if "message" in event:
            m = str(event["message"])
            event["message"] = m
            if "[Lifecycle]" not in m:
                self._session.post(url=self.cfg.get_api_url(*project), data=json.dumps(event), headers=headers)

    def _send_exception(self, project, e: BaseException):
        def prepare(ev):
            ev["message"] = "".join(traceback.format_exception(type(e), e, e.__traceback__)),
            ev["exception"] = {
                "values": [
                    {
                        "type": type(e).__name__,
                        "value": str(e),
                        "stacktrace": {
                            "frames": [
                                {
                                    "filename": frame.filename,
                                    "lineno": frame.lineno,
                                    "function": frame.name,
                                    "context_line": frame.line,
                                }
                                for frame in traceback.extract_tb(e.__traceback__)
                            ]
                        },
                    }
                ]
            },

        return self._send_event(project, prepare)
