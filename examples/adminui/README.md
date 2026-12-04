# adminui

Flet admin shell for a Python service: login, logs, files, and users. Accounts are rows in a local SQLite database. The UI is served in the browser on the same port as the HTTP API.

Author: [Anton Itskovich](https://github.com/itskovichanton/)

The library is `sdk/src/allgreen/adminui`. This directory is only the demo process: it puts `sdk/` on `sys.path` and opens the shell on port 8550. Import `src.allgreen.adminui.bootstrap`, then mount `AdminUiApiSupport`.

## Run the demo

From `examples/adminui`:

```bash
cp config.template.yml config.yml
python main.py
```

Browser: http://127.0.0.1:8550

## Mount it on another FastAPI app

```python
import src.allgreen.adminui.bootstrap  # registers the beans
from src.allgreen.adminui.frontend.support import AdminUiApiSupport

# AdminUiApiSupport is an injected bean.
# support.mount(app) adds the login API.
# support.mount_ui(app) adds the Flet UI after your own routes.
```

`ui.title` in `config.yml` is the name on the login screen.
