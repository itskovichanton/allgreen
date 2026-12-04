# sdk

Shared Python library for Allgreen services. Import it as `src.allgreen`. Put `sdk/` on `PYTHONPATH`. The services do that from `main.py`.

Author: [Anton Itskovich](https://github.com/itskovichanton/)

Included here:

- `infra_middleware` mounts health, CORS, and the HTTP log on FastAPI
- `jwt` signs and checks PIN tokens (`jwt-generator.secret`)
- `db.peewee_log` writes each SQL statement to the service log
- `apis.alerts` posts to the alerts service (`alerts.url`)
- `err_sink` forwards 5xx responses to RabbitMQ when `infra.err_queue_url` is set
- `adminui` is the Flet admin shell (login, logs, files, users). `InfraFastAPISupport` mounts it when `infra.webui_on` is true

The library uses `mybootstrap_core_itskovichanton`, `mybootstrap_ioc_itskovichanton`, `mybootstrap_mvc_itskovichanton`, `mybootstrap_mvc_fastapi_itskovichanton`, and `mybootstrap_pyauth_itskovichanton`. Those packages stay outside this repository.
