"""Write config.yml for one service from environment variables."""

import os
import sys
from pathlib import Path
from urllib.parse import quote

import yaml


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def flag(name: str, default: str = "false") -> bool:
    return env(name, default).strip().lower() in {"1", "true", "yes", "on"}


def pg(database: str) -> dict:
    return {
        "host": env("PGHOST", "localhost"),
        "port": int(env("PGPORT", "5432")),
        "user": env("PGUSER", "allgreen"),
        "password": env("PGPASSWORD", "allgreen"),
        "database": database,
    }


def redis() -> dict:
    return {"host": env("REDIS_HOST", "localhost"), "port": int(env("REDIS_PORT", "6379"))}


def rabbit() -> tuple[str, dict]:
    """Empty host turns the error queue off. The stack still serves the API."""
    host = env("RABBIT_HOST", "")
    if not host:
        return "", {
            "host": "",
            "port": 5672,
            "username": None,
            "password": None,
            "queue_name": "app-errors",
            "accept_all": True,
        }
    port = env("RABBIT_PORT", "5672") or "5672"
    user = env("RABBIT_USER", "allgreen")
    password = env("RABBIT_PASSWORD", "") or env("ALLGREEN_PASSWORD", "allgreen")
    url = env("ERR_QUEUE_URL", "") or (
        f"amqp://{quote(user, safe='')}:{quote(password, safe='')}@{host}:{port}/"
    )
    return url, {
        "host": host,
        "port": int(port),
        "username": user,
        "password": password,
        "queue_name": "app-errors",
        "accept_all": True,
    }


def infra() -> dict:
    url, _hook = rabbit()
    return {"webui_on": False, "err_queue_url": url}


def serviceapi() -> dict:
    return {
        "app": {"version": env("APP_VERSION", "1.0.0"), "name": "allgreen-serviceapi"},
        "server": {"host": "0.0.0.0", "port": int(env("SERVICEAPI_PORT", "8081"))},
        "auth": {
            "username": env("SERVICEAPI_AUTH_USER", "serviceapi"),
            "password": env("SERVICEAPI_AUTH_PASSWORD", "allgreen"),
        },
        "pgdb": pg(env("SERVICEAPI_DB", "allgreen")),
        "redis": redis(),
        "adminapi": {
            "url": env("ADMINAPI_URL", "http://127.0.0.1:8082"),
            "s2s": {
                "username": env("ADMINAPI_AUTH_USER", "adminapi"),
                "password": env("ADMINAPI_AUTH_PASSWORD", "allgreen"),
            },
        },
        "alerts": {
            "url": env("ALERTS_URL", "http://127.0.0.1:8084"),
            "enabled": flag("ALERTS_ENABLED", "false"),
        },
        "agent": {
            "port": int(env("AGENT_PORT", "4001")),
            "username": env("AGENT_USER", "agent"),
            "password": env("AGENT_PASSWORD", "allgreen"),
        },
        "healthcheck": {
            "url": env("HEALTHCHECK_URL", ""),
            "ignore_dev_machines": True,
            "ignore_dev_deploys": True,
            "auth": {"username": env("HEALTHCHECK_USER", ""), "password": env("HEALTHCHECK_PASSWORD", "")},
        },
        "jwt-generator": {"secret": env("JWT_SECRET", "allgreen")},
        "s3": {
            "endpoint": env("S3_ENDPOINT", ""),
            "access_key": env("S3_ACCESS_KEY", ""),
            "secret_key": env("S3_SECRET_KEY", ""),
            "bucket": env("S3_BUCKET", "allgreen"),
            "region": env("S3_REGION", "us-east-1"),
        },
        "sentry": {"host": env("SENTRY_HOST", "")},
        "err_hook": rabbit()[1],
        "infra": infra(),
        "dev": {},
        "prod": {},
    }


def adminapi() -> dict:
    return {
        "app": {"version": env("APP_VERSION", "1.0.0"), "name": "allgreen-adminapi"},
        "server": {"host": "0.0.0.0", "port": int(env("ADMINAPI_PORT", "8082"))},
        "auth": {
            "username": env("ADMINAPI_AUTH_USER", "adminapi"),
            "password": env("ADMINAPI_AUTH_PASSWORD", "allgreen"),
        },
        "pgdb": pg(env("ADMINAPI_DB", "allgreen_admin")),
        "redis": redis(),
        "serviceapi": {
            "url": env("SERVICEAPI_URL", "http://127.0.0.1:8081"),
            "s2s": {
                "username": env("SERVICEAPI_AUTH_USER", "serviceapi"),
                "password": env("SERVICEAPI_AUTH_PASSWORD", "allgreen"),
            },
        },
        "alerts": {"url": env("ALERTS_URL", "http://127.0.0.1:8084")},
        "s3": {
            "endpoint": env("S3_ENDPOINT", ""),
            "access_key": env("S3_ACCESS_KEY", ""),
            "secret_key": env("S3_SECRET_KEY", ""),
            "bucket": env("S3_BUCKET", "allgreen"),
            "region": env("S3_REGION", "us-east-1"),
        },
        "jwt-generator": {"secret": env("JWT_SECRET", "allgreen")},
        "infra": infra(),
        "dev": {},
        "prod": {},
    }


def alerts() -> dict:
    return {
        "app": {"version": env("APP_VERSION", "1.0.0"), "name": "allgreen-alerts"},
        "server": {"host": "0.0.0.0", "port": int(env("ALERTS_PORT", "8084"))},
        "telegram": {
            "token": env("TELEGRAM_TOKEN", ""),
            "polling": True,
        },
        "redis": redis(),
        "adminapi": {
            "url": env("ADMINAPI_URL", "http://127.0.0.1:8082"),
            "s2s": {
                "username": env("ADMINAPI_AUTH_USER", "adminapi"),
                "password": env("ADMINAPI_AUTH_PASSWORD", "allgreen"),
            },
        },
        "paas": {
            "url": env("SERVICEAPI_URL", "http://127.0.0.1:8081"),
            "s2s": {
                "username": env("SERVICEAPI_AUTH_USER", "serviceapi"),
                "password": env("SERVICEAPI_AUTH_PASSWORD", "allgreen"),
            },
        },
        "infra": infra(),
        "dev": {},
        "prod": {},
    }


def example() -> dict:
    shared = infra()
    shared["webui_on"] = True
    return {
        "app": {"version": env("APP_VERSION", "1.0.0"), "name": "allgreen-example"},
        "server": {"host": "0.0.0.0", "port": int(env("EXAMPLE_PORT", "8090"))},
        "redis": redis(),
        "adminapi": {"url": env("ADMINAPI_URL", "http://127.0.0.1:8082")},
        "ui": {
            "title": "Example",
            "developer": "Anton Itskovich (https://github.com/itskovichanton/)",
        },
        "infra": shared,
        "moments": {
            "interval": True,
            "calendar": True,
            "cron": True,
        },
        "dev": {},
        "prod": {},
    }


def adminui() -> dict:
    return {
        "app": {"version": env("APP_VERSION", "1.0.0"), "name": "allgreen-adminui"},
        "server": {"host": "0.0.0.0", "port": int(env("ADMINUI_PORT", "8550"))},
        "adminapi": {"url": env("ADMINAPI_URL", "http://127.0.0.1:8082")},
        "ui": {
            "title": "Allgreen",
            "developer": "Anton Itskovich (https://github.com/itskovichanton/)",
        },
        "dev": {},
        "prod": {},
    }


BUILDERS = {
    "serviceapi": serviceapi,
    "adminapi": adminapi,
    "alerts": alerts,
    "adminui": adminui,
    "example": example,
}


def main() -> None:
    service = sys.argv[1]
    target = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(service) / "config.yml"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(yaml.safe_dump(BUILDERS[service](), sort_keys=False, allow_unicode=True), encoding="utf-8")
    print(target)


if __name__ == "__main__":
    main()
