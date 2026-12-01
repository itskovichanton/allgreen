import os.path

import uvicorn
from fastapi import FastAPI, Body
from src.allgreen.infra_middleware import InfraFastAPISupport
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_ioc_itskovichanton.config import ConfigService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_ioc_itskovichanton.utils import default_dataclass_field
from src.mybootstrap_mvc_fastapi_itskovichanton.error_handler import ErrorHandlerFastAPISupport
from src.mybootstrap_mvc_fastapi_itskovichanton.presenters import AnyResultPresenterImpl, JSONResultPresenterImpl
from src.mybootstrap_mvc_itskovichanton.result_presenter import ResultPresenter
from src.mybootstrap_pyauth_itskovichanton.frontend.support import AuthFastAPISupport
from src.mybootstrap_pyauth_itskovichanton.frontend.utils import get_caller_from_request
from starlette.requests import Request
from starlette.responses import FileResponse
from starlette.staticfiles import StaticFiles

from src.allgreen.adminapi.backend.entity.common import SearchServiceQuery
from src.allgreen.adminapi.frontend.controller import Controller


@bean(port=("server.port", int, 8082), host=("server.host", str, "0.0.0.0"))
class Server:
    config_service: ConfigService
    error_handler_fast_api_support: ErrorHandlerFastAPISupport
    auth_support: AuthFastAPISupport
    presenter: ResultPresenter = default_dataclass_field(JSONResultPresenterImpl(exclude_unset=True))
    file_presenter: ResultPresenter = default_dataclass_field(AnyResultPresenterImpl())
    controller: Controller
    logger_service: LoggerService
    infra_support: InfraFastAPISupport

    def init(self, **kwargs):
        self.fast_api = self.init_fast_api()
        self.add_routes()

    def start(self):
        uvicorn.run(self.fast_api, port=self.port, host=self.host)

    def init_fast_api(self) -> FastAPI:
        r = FastAPI(title='Allgreen admin API', debug=False)
        r.mount("/static", StaticFiles(directory=self.config_service.dir("static")), name="static")
        self.error_handler_fast_api_support.mount(r)
        self.auth_support.mount(r)
        self.infra_support.mount(r)
        return r

    def add_routes(self):
        @self.fast_api.get("/deploy/{action}")
        async def execute_action_on_deploy(request: Request, deploy_name: str, machine: str, action: str):
            return self.presenter.present(
                await self.controller.execute_action_on_deploy(
                    get_caller_from_request(request), deploy_name, action, machine,
                ),
            )

        @self.fast_api.get("/machine/team")
        async def get_machine_team(request: Request, ip):
            return self.presenter.present(
                await self.controller.get_machine_team(caller=get_caller_from_request(request), ip=ip),
            )

        @self.fast_api.get("/service/files")
        async def list_service_files(request: Request, service: str):
            return self.presenter.present(
                await self.controller.list_service_files(caller=get_caller_from_request(request), service=service),
            )

        @self.fast_api.get("/service/files/download")
        async def download_service_file(request: Request, service: str, name: str):
            return self.file_presenter.present(
                await self.controller.download_service_file(
                    caller=get_caller_from_request(request), service=service, name=name,
                ),
            )

        @self.fast_api.get("/service/team")
        async def get_service_team(request: Request, service):
            return self.presenter.present(
                await self.controller.get_service_team(caller=get_caller_from_request(request), service=service),
            )

        @self.fast_api.post("/service/update")
        async def update_service(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.update_service(caller=get_caller_from_request(request), body=body),
            )

        @self.fast_api.post("/service/search")
        async def service_search(request: Request, q: SearchServiceQuery):
            return self.presenter.present(
                await self.controller.search_services(caller=get_caller_from_request(request), query=q),
            )

        @self.fast_api.get("/commons")
        async def commons(request: Request):
            return self.presenter.present(
                await self.controller.get_commons(caller=get_caller_from_request(request)),
            )

        @self.fast_api.get("/static")
        async def get_image(filename: str):
            return FileResponse(os.path.join(self.config_service.dir("static"), filename))

        @self.fast_api.post("/deploy/search")
        async def search_deploys(request: Request, kwargs: dict):
            return self.presenter.present(
                await self.controller.search_deploys(caller=get_caller_from_request(request), **kwargs))

        @self.fast_api.get("/settings/telegram")
        async def get_telegram_settings(request: Request):
            return self.presenter.present(
                await self.controller.get_telegram_settings(get_caller_from_request(request)))

        @self.fast_api.post("/settings/telegram")
        async def save_telegram_settings(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.save_telegram_settings(get_caller_from_request(request), body))

        @self.fast_api.get("/settings/mail")
        async def get_mail_settings(request: Request):
            return self.presenter.present(
                await self.controller.get_mail_settings(get_caller_from_request(request)))

        @self.fast_api.post("/settings/mail")
        async def save_mail_settings(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.save_mail_settings(get_caller_from_request(request), body))

        @self.fast_api.post("/settings/mail/test")
        async def send_test_mail(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.send_test_mail(get_caller_from_request(request), body.get("to")))

        @self.fast_api.post("/settings/mail/apply-glitchtip")
        async def apply_glitchtip(request: Request):
            return self.presenter.present(
                await self.controller.apply_glitchtip(get_caller_from_request(request)))

        @self.fast_api.get("/settings/runtime")
        async def runtime_settings(request: Request):
            return self.presenter.present(
                await self.controller.runtime_settings(get_caller_from_request(request)))

        @self.fast_api.get("/user/me")
        async def user_me(request: Request):
            return self.presenter.present(await self.controller.me(get_caller_from_request(request)))

        @self.fast_api.get("/user/catalog")
        async def user_catalog(request: Request):
            return self.presenter.present(await self.controller.user_catalog(get_caller_from_request(request)))

        @self.fast_api.post("/user/search")
        async def user_search(request: Request):
            return self.presenter.present(await self.controller.list_users(get_caller_from_request(request)))

        @self.fast_api.post("/user/create")
        async def user_create(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.create_user(get_caller_from_request(request), body))

        @self.fast_api.post("/user/update")
        async def user_update(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.update_user(get_caller_from_request(request), body))

        @self.fast_api.post("/user/delete")
        async def user_delete(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.delete_user(get_caller_from_request(request), body.get("id")))

        @self.fast_api.post("/machine/search")
        async def machine_search(request: Request):
            return self.presenter.present(
                await self.controller.list_machines(get_caller_from_request(request)))

        @self.fast_api.post("/machine/save")
        async def machine_save(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.save_machine(get_caller_from_request(request), body))

        @self.fast_api.post("/machine/delete")
        async def machine_delete(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.delete_machine(get_caller_from_request(request), body.get("ip")))

        @self.fast_api.post("/telegram/verify")
        async def telegram_verify(request: Request, body: dict = Body(...)):
            return self.presenter.present(await self.controller.telegram_verify(
                get_caller_from_request(request), body.get("telegram_username"), body.get("chat_id")))

        @self.fast_api.post("/telegram/reset-pin")
        async def telegram_reset_pin(request: Request, body: dict = Body(...)):
            return self.presenter.present(await self.controller.telegram_reset_pin(
                get_caller_from_request(request), body.get("telegram_username")))

        @self.fast_api.post("/telegram/daily-pins")
        async def telegram_daily_pins(request: Request):
            return self.presenter.present(
                await self.controller.telegram_daily_pins(get_caller_from_request(request)))

        @self.fast_api.get("/user")
        async def get_user(request: Request, id: int):
            return self.presenter.present(
                await self.controller.get_user(caller=get_caller_from_request(request), user_id=id),
            )

        @self.fast_api.post("/login/pin")
        async def login_with_pin(request: Request, username: str = Body(...), pin: str = Body(...)):
            return self.presenter.present(
                await self.controller.login_with_pin(username=username, pin=pin),
            )

        @self.fast_api.post("/login/validate")
        async def login_validate(request: Request, data=Body(...)):
            return self.presenter.present(
                await self.controller.validate_token(data["token"]),
            )
