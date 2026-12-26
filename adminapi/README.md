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
| GET | `/service/files` | Files serviceapi copied into S3 from the `files` in a service's `allgreen/info.yml`, or from `materials/paas` when the service has no info.yml |
| GET / PUT | `/service/links` | Links on a card. PUT replaces the list |
| GET / PUT | `/service/contacts` | Contacts on a card (name, description, Telegram). They are not Allgreen accounts. PUT replaces the list |
| GET / PUT | `/service/workgroups` | Workgroups on a card (title, Telegram). PUT replaces the list |
| GET | `/service/sync-state` | Whether the card exists and when it was last synced from info.yml |
| POST | `/service/info-sync` | Sync a card from the running service, `{service, mode}` with mode `soft` or `hard`. Calls serviceapi |
| POST | `/service/info-apply` | Apply info.yml that serviceapi read, `{service, mode, info}`. Creates the card when it is missing |

`POST /service/search` with `short: false` also returns `contacts`, `workgroups`, and `info_synced_at`.

Soft sync fills only empty card fields and adds links, contacts, and workgroups the card does not have. Hard sync overwrites the fields info.yml sets and replaces the three lists. A blank or missing value in info.yml never clears a card field.

`auth.username` and `auth.password` are the account serviceapi uses. `serviceapi.s2s` is the account this process uses when it calls serviceapi. The passwords have to match on both sides.
