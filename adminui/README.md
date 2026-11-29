## Описание

Общая Flet-библиотека UI для Python-админок: логин, фон и базовые компоненты. Продуктовое приложение импортирует пакет, монтирует `MbulakUIAPISupport` (`POST /webui/login` и остальные методы оболочки) и рисует свою спецчасть поверх общей `MainPage`. Учётные записи хранятся в SQLite, таблица `users`, через Peewee. Flet открывается в браузере на том же порту, что и HTTP API.

## Процедуры БД

Хранимых процедур нет. Пользователи читаются и пишутся как строки таблицы SQLite.

## Схема работы

```mermaid
sequenceDiagram
    participant Browser as Браузер
    participant UI as mbulakui
    participant DB as SQLite users
    Browser->>UI: POST /webui/login
    UI->>DB: найти пользователя
    DB-->>UI: учётка и роль
    UI-->>Browser: сессия и общая страница
```

## Сценарии

### Вход в админку

1. Браузер отправляет `POST /webui/login` с логином и паролем.
2. Пустой логин или пароль отклоняется.
3. Библиотека ищет пользователя в таблице SQLite `users`. Если учётки нет, вход запрещён.
4. Пароль сверяется с сохранённым. Несовпадение запрещает вход.
5. При успехе пароль в ответе очищается, браузер получает учётку и роль и открывает общую страницу.

# mbulakui

Общая Flet-библиотека UI для Python-проектов: логин, фон, базовые компоненты.
Продуктовые приложения подключают пакет и рисуют свой экран поверх общих частей.

Flet всегда запускается **в браузере** вместе с HTTP API на порту из `config.yml`.

## Как запустить

Нужен Python 3.12: `/Library/Frameworks/Python.framework/Versions/3.12/bin/python3`.

```bash
cd /Users/itskovich/IdeaProjects/mbulakui
make run
```

или `python main.py`. Браузер: **http://127.0.0.1:8550**. Swagger: http://127.0.0.1:8550/docs

Рабочая директория — корень репозитория (`config.yml`). Остановка: Ctrl+C.

## Структура

```
src/mbulakui/
  frontend/support.py   # MbulakUIAPISupport.mount() — /webui/login и остальные API
  presenter/server.py   # тестовый FastAPI + Flet
  usecase/login.py
  repo/user.py
  infra/db.py
  pages/login.py
  pages/main.py
  test/app.py
```

В другом проекте:

В либе ОбщЧасть (`MainPage`) общая для всех админок. Продукт импортирует `bootstrap`, затем свой `MainPageImpl(MainContent)` — только СпецЧасть (`body`).

```python
import src.mbulakui.bootstrap  # регистрирует bean'ы либы
from src.mbulakui.frontend.support import MbulakUIAPISupport
from src.mbulakui.pages.main import MainContent

@bean
class MainPageImpl(MainContent):
    def body(self, page) -> ft.Control:
        ...

@bean
class Server:
    mbulak_ui_api: MbulakUIAPISupport

    def init_fast_api(self) -> FastAPI:
        app = FastAPI()
        self.mbulak_ui_api.mount(app)      # POST /webui/login
        return app

    def init(self):
        self.fast_api = self.init_fast_api()
        self.add_routes()
        self.mbulak_ui_api.mount_ui(self.fast_api)  # Flet, после маршрутов продукта
```

Название на логине — `ui.title` в `config.yml`. Админка бьёт в эндпоинты `MbulakUIAPISupport`.
