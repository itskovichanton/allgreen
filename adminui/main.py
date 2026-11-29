"""
Точка входа тестового UI mbulakui.

Запуск:
  python main.py
  (из корня репозитория или через IntelliJ Run Configuration)
"""

from __future__ import annotations

import sys
from pathlib import Path


def _bootstrap_sys_path() -> None:
    """Добавляет корень репозитория в sys.path, чтобы работали импорты src.mbulakui.*."""
    repo_root = Path(__file__).resolve().parent
    path_str = str(repo_root)
    if path_str not in sys.path:
        sys.path.insert(0, path_str)


_bootstrap_sys_path()

from src.mybootstrap_core_itskovichanton.di import injector  # noqa: E402

from adminui.src.allgreen.serviceadminui.test.app import UITestApp  # noqa: E402


def main() -> None:
    app = injector().inject(UITestApp)
    app.run()


def quit_handler(signo, _frame):
    print("Interrupted by %d, shutting down" % signo)
    raise SystemExit(0)


if __name__ == "__main__":
    import signal

    for sig in ("TERM", "HUP", "INT"):
        sig_name = "SIG" + sig
        if hasattr(signal, sig_name):
            sig_obj = getattr(signal, sig_name)
            if sig_obj:
                signal.signal(sig_obj, quit_handler)
    main()
