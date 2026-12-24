# serviceapi

Control plane for Allgreen. It asks the agent on each machine for deploys, stores health in Postgres, restarts a failed deploy with backoff, resolves `eureka://` names to an internal address, and builds the call graph.

Author: [Anton Itskovich](https://github.com/itskovichanton/)

## Run

```bash
cp config.template.yml config.yml
python main.py
```

Default port is **8081**. Postgres database `allgreen`, Redis, RabbitMQ, and `adminapi` are the dependencies. Settings are listed in `config.template.yml`. `err_hook` consumes queue `app-errors`.

## HTTP

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/deploy/list` | Deploys from every machine |
| GET | `/deploy/{action}` | `restart` or `stop` |
| GET | `/deploy-url/get_internal_url` | Resolve `eureka://` or return the URL unchanged |
| GET | `/links` | Call graph |
| GET | `/checklistapp/get_items` | Health rows for the web UI |
| POST | `/user/auth_with_pin` | PIN login, proxied to adminapi |
| GET | `/webhook/sentry` | Sentry webhook |

Background loops check machines and deploys. A failed deploy is restarted after 60s, 120s, 240s, then at most every 10 minutes. The counters are in Redis.
