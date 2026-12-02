# adminapi

Catalog and entry API for the Allgreen web UI. Services, categories, users, permissions, and PIN login live in Postgres (`allgreen_admin`). Deploy search and restart/stop are checked here and executed by serviceapi.

Author: [Anton Itskovich](https://github.com/itskovichanton/)

## Run

```bash
cp config.template.yml config.yml
python main.py
```

Default port is **8082**.

## HTTP

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/service/search` | Catalog search |
| GET | `/service/team` | People on a service |
| GET | `/machine/team` | People on a machine |
| GET | `/commons` | Service groups, categories, permissions |
| POST | `/deploy/search` | Deploys, via serviceapi |
| GET | `/deploy/{action}` | Restart or stop, via serviceapi |
| GET | `/user` | One user |
| POST | `/login/pin` | PIN login, returns a JWT |
| POST | `/login/validate` | Check that JWT |
| GET | `/service/files` | Files serviceapi copied from a service's `materials/paas` into S3 |

`auth.username` and `auth.password` are the account serviceapi uses. `serviceapi.s2s` is the account this process uses when it calls serviceapi. The passwords have to match on both sides.
