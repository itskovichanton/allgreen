import os.path
from dataclasses import dataclass
from typing import Any

import uvicorn
from fastapi import FastAPI, Body, File, Form, UploadFile
from src.allgreen.infra_middleware import InfraFastAPISupport
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_ioc_itskovichanton.config import ConfigService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_ioc_itskovichanton.utils import default_dataclass_field
from src.mybootstrap_mvc_fastapi_itskovichanton.error_handler import ErrorHandlerFastAPISupport
from src.mybootstrap_mvc_fastapi_itskovichanton.presenters import JSONResultPresenterImpl
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException
from src.mybootstrap_mvc_itskovichanton.pipeline import Result
from src.mybootstrap_mvc_itskovichanton.result_presenter import ResultPresenter
from src.mybootstrap_pyauth_itskovichanton.backend.auth import Authentificator
from src.mybootstrap_pyauth_itskovichanton.backend.session_storage import SessionStorage
from src.mybootstrap_pyauth_itskovichanton.entities import AuthArgs, Session, User
from src.mybootstrap_pyauth_itskovichanton.frontend.support import AuthFastAPISupport
from src.mybootstrap_pyauth_itskovichanton.frontend.utils import get_caller_from_request
from starlette.requests import Request
from starlette.responses import FileResponse, Response
from starlette.staticfiles import StaticFiles

from src.allgreen.adminapi.backend.entity.common import SearchServiceQuery
from src.allgreen.adminapi.backend.usecase.service_files import StoredFile
from src.allgreen.adminapi.frontend.controller import Controller


@dataclass
class StoredFilePresenter(ResultPresenter):
    """Download body comes from S3, so there is no path on disk."""

    error_presenter: ResultPresenter = default_dataclass_field(JSONResultPresenterImpl())

    def present(self, r: Result) -> Any:
        r = self.preprocess_result(r)
        if r.error:
            return self.error_presenter.present(r)
        body: StoredFile = r.result
        filename = (body.filename or "file").replace('"', "")
        return Response(
            content=body.data,
            media_type=body.content_type or "application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )


@bean(port=("server.port", int, 8082), host=("server.host", str, "0.0.0.0"))
class Server:
    config_service: ConfigService
    error_handler_fast_api_support: ErrorHandlerFastAPISupport
    auth_support: AuthFastAPISupport
    presenter: ResultPresenter = default_dataclass_field(JSONResultPresenterImpl(exclude_unset=True))
    file_presenter: ResultPresenter = default_dataclass_field(StoredFilePresenter())
    controller: Controller
    logger_service: LoggerService
    infra_support: InfraFastAPISupport
    auther: Authentificator
    session_storage: SessionStorage

    def caller(self, request: Request):
        """Browser calls carry sessionToken. Service calls carry Basic auth.

        The service account is registered once at startup, and that session
        expires after two hours. A later Basic call then looks like a missing
        user. Open a new session from the password when the old one is gone.
        """
        caller = get_caller_from_request(request)
        args = caller.auth_args
        if not args or not args.username or not args.password or args.session_token:
            return caller
        found = self.session_storage.find_session(Session(account=User(username=args.username)))
        if found:
            caller.session = found
            return caller
        try:
            caller.session = self.auther.login(AuthArgs(username=args.username, password=args.password))
        except CoreException:
            return caller
        return caller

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
                    self.caller(request), deploy_name, action, machine,
                ),
            )

        @self.fast_api.get("/machine/team")
        async def get_machine_team(request: Request, ip):
            return self.presenter.present(
                await self.controller.get_machine_team(caller=self.caller(request), ip=ip),
            )

        @self.fast_api.get("/service/files")
        async def list_service_files(request: Request, service: str):
            return self.presenter.present(
                await self.controller.list_service_files(caller=self.caller(request), service=service),
            )

        @self.fast_api.get("/service/files/download")
        async def download_service_file(request: Request, service: str, name: str):
            return self.file_presenter.present(
                await self.controller.download_service_file(
                    caller=self.caller(request), service=service, name=name,
                ),
            )

        @self.fast_api.get("/service/links")
        async def list_service_links(request: Request, service: str):
            return self.presenter.present(
                await self.controller.list_service_links(caller=self.caller(request), service=service),
            )

        @self.fast_api.put("/service/links")
        async def replace_service_links(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.replace_service_links(caller=self.caller(request), body=body),
            )

        @self.fast_api.get("/service/contacts")
        async def list_service_contacts(request: Request, service: str):
            return self.presenter.present(
                await self.controller.list_service_contacts(caller=self.caller(request), service=service),
            )

        @self.fast_api.put("/service/contacts")
        async def replace_service_contacts(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.replace_service_contacts(caller=self.caller(request), body=body),
            )

        @self.fast_api.get("/service/workgroups")
        async def list_service_workgroups(request: Request, service: str):
            return self.presenter.present(
                await self.controller.list_service_workgroups(caller=self.caller(request), service=service),
            )

        @self.fast_api.put("/service/workgroups")
        async def replace_service_workgroups(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.replace_service_workgroups(caller=self.caller(request), body=body),
            )

        @self.fast_api.get("/service/sync-state")
        async def service_sync_state(request: Request, service: str):
            return self.presenter.present(
                await self.controller.service_sync_state(caller=self.caller(request), service=service),
            )

        @self.fast_api.post("/service/info-sync")
        async def sync_service_info(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.sync_service_info(caller=self.caller(request), body=body),
            )

        @self.fast_api.post("/service/info-apply")
        async def apply_service_info(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.apply_service_info(caller=self.caller(request), body=body),
            )

        @self.fast_api.post("/service/team-fill")
        async def fill_empty_service_team(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.fill_empty_service_team(caller=self.caller(request), body=body),
            )

        @self.fast_api.get("/service/team")
        async def get_service_team(request: Request, service):
            return self.presenter.present(
                await self.controller.get_service_team(caller=self.caller(request), service=service),
            )

        @self.fast_api.post("/service/update")
        async def update_service(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.update_service(caller=self.caller(request), body=body),
            )

        @self.fast_api.post("/service/search")
        async def service_search(request: Request, q: SearchServiceQuery):
            return self.presenter.present(
                await self.controller.search_services(caller=self.caller(request), query=q),
            )

        @self.fast_api.get("/commons")
        async def commons(request: Request):
            return self.presenter.present(
                await self.controller.get_commons(caller=self.caller(request)),
            )

        @self.fast_api.get("/static")
        async def get_image(filename: str):
            return FileResponse(os.path.join(self.config_service.dir("static"), filename))

        @self.fast_api.post("/deploy/search")
        async def search_deploys(request: Request, kwargs: dict):
            return self.presenter.present(
                await self.controller.search_deploys(caller=self.caller(request), **kwargs))

        @self.fast_api.get("/settings/telegram")
        async def get_telegram_settings(request: Request):
            return self.presenter.present(
                await self.controller.get_telegram_settings(self.caller(request)))

        @self.fast_api.post("/settings/telegram")
        async def save_telegram_settings(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.save_telegram_settings(self.caller(request), body))

        @self.fast_api.post("/settings/telegram/pairing-code")
        async def issue_pairing_code(request: Request):
            return self.presenter.present(
                await self.controller.issue_pairing_code(self.caller(request)))

        @self.fast_api.post("/settings/telegram/unbind")
        async def unbind_telegram_group(request: Request):
            return self.presenter.present(
                await self.controller.unbind_telegram_group(self.caller(request)))

        @self.fast_api.get("/settings/mail")
        async def get_mail_settings(request: Request):
            return self.presenter.present(
                await self.controller.get_mail_settings(self.caller(request)))

        @self.fast_api.post("/settings/mail")
        async def save_mail_settings(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.save_mail_settings(self.caller(request), body))

        @self.fast_api.post("/settings/mail/test")
        async def send_test_mail(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.send_test_mail(self.caller(request), body.get("to")))

        @self.fast_api.get("/settings/reports")
        async def get_report_settings(request: Request):
            return self.presenter.present(
                await self.controller.get_report_settings(self.caller(request)))

        @self.fast_api.post("/settings/reports")
        async def save_report_settings(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.save_report_settings(self.caller(request), body))

        @self.fast_api.post("/settings/reports/send")
        async def send_report_now(request: Request):
            return self.presenter.present(
                await self.controller.send_report_now(self.caller(request)))

        @self.fast_api.post("/settings/mail/apply-glitchtip")
        async def apply_glitchtip(request: Request):
            return self.presenter.present(
                await self.controller.apply_glitchtip(self.caller(request)))

        @self.fast_api.get("/settings/runtime")
        async def runtime_settings(request: Request):
            return self.presenter.present(
                await self.controller.runtime_settings(self.caller(request)))

        @self.fast_api.get("/settings/service")
        async def get_service_health_settings(request: Request):
            return self.presenter.present(
                await self.controller.get_service_health_settings(self.caller(request)))

        @self.fast_api.post("/settings/service")
        async def apply_service_health_settings(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.apply_service_health_settings(self.caller(request), body))

        @self.fast_api.get("/settings/service/{service}")
        async def get_one_service_health_settings(request: Request, service: str):
            return self.presenter.present(
                await self.controller.get_one_service_health_settings(self.caller(request), service))

        @self.fast_api.post("/settings/service/{service}")
        async def apply_one_service_health_settings(request: Request, service: str, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.apply_one_service_health_settings(
                    self.caller(request), service, body))

        @self.fast_api.post("/service/healthcheck")
        async def set_service_healthcheck(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.set_service_healthcheck(self.caller(request), body))

        @self.fast_api.put("/links/node")
        async def save_link_node(request: Request, body: dict = Body(...)):
            return self.presenter.present(await self.controller.save_link_node(self.caller(request), body))

        @self.fast_api.delete("/links/node")
        async def clear_link_node(request: Request, place: str):
            return self.presenter.present(await self.controller.clear_link_node(self.caller(request), place))

        @self.fast_api.get("/links/node/authors")
        async def link_node_authors(request: Request):
            return self.presenter.present(await self.controller.link_node_authors(self.caller(request)))

        @self.fast_api.get("/user/me")
        async def user_me(request: Request):
            return self.presenter.present(await self.controller.me(self.caller(request)))

        @self.fast_api.post("/user/me/timezone")
        async def user_me_timezone(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.update_my_timezone(self.caller(request), body))

        @self.fast_api.get("/user/catalog")
        async def user_catalog(request: Request):
            return self.presenter.present(await self.controller.user_catalog(self.caller(request)))

        @self.fast_api.post("/user/search")
        async def user_search(request: Request):
            return self.presenter.present(await self.controller.list_users(self.caller(request)))

        @self.fast_api.post("/user/create")
        async def user_create(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.create_user(self.caller(request), body))

        @self.fast_api.post("/user/update")
        async def user_update(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.update_user(self.caller(request), body))

        @self.fast_api.post("/user/delete")
        async def user_delete(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.delete_user(self.caller(request), body.get("id")))

        @self.fast_api.post("/user/avatar")
        async def set_avatar(request: Request, file: UploadFile = File(...), user_id: int = Form(...)):
            data = await file.read()
            return self.presenter.present(
                await self.controller.set_avatar(self.caller(request), user_id, data))

        @self.fast_api.post("/user/avatar/clear")
        async def clear_avatar(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.clear_avatar(self.caller(request), body.get("id")))

        @self.fast_api.get("/user/avatar/{user_id}")
        async def read_avatar(request: Request, user_id: int):
            result = await self.controller.read_avatar(self.caller(request), user_id)
            if result.error:
                return self.presenter.present(result)
            data, content_type = result.result
            return Response(content=data, media_type=content_type, headers={"Cache-Control": "private, max-age=60"})

        @self.fast_api.post("/machine/search")
        async def machine_search(request: Request):
            return self.presenter.present(
                await self.controller.list_machines(self.caller(request)))

        @self.fast_api.post("/machine/save")
        async def machine_save(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.save_machine(self.caller(request), body))

        @self.fast_api.post("/machine/delete")
        async def machine_delete(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.delete_machine(self.caller(request), body.get("ip")))

        @self.fast_api.post("/machine/overview")
        async def machine_overview(request: Request, body: dict | None = Body(None)):
            return self.presenter.present(
                await self.controller.machine_overview(self.caller(request), (body or {}).get("ip")))

        @self.fast_api.post("/machine/reboot")
        async def reboot_machine(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.reboot_machine(self.caller(request), body.get("ip")))

        @self.fast_api.post("/machine/duty")
        async def assign_machine_duty(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.assign_machine_duty(
                    self.caller(request), body.get("ip"), body.get("user_id"), body.get("role")))

        @self.fast_api.post("/machine/duty/clear")
        async def clear_machine_duty(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.clear_machine_duty(self.caller(request), body.get("ip"), body.get("user_id")))

        @self.fast_api.get("/machine/duty/roster")
        async def machine_duty_roster(request: Request):
            return self.presenter.present(
                await self.controller.machine_duty_roster(self.caller(request)))

        @self.fast_api.post("/machine/duty/notify")
        async def notify_machine_duty(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.notify_machine_duty(
                    self.caller(request), body.get("ip"), body.get("subject"), body.get("message"),
                    body.get("take") if isinstance(body.get("take"), dict) else None))

        @self.fast_api.post("/service/duty")
        async def assign_service_duty(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.assign_service_duty(
                    self.caller(request), body.get("service_id"), body.get("user_id"), body.get("role")))

        @self.fast_api.post("/service/duty/clear")
        async def clear_service_duty(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.clear_service_duty(
                    self.caller(request), body.get("service_id"), body.get("user_id")))

        @self.fast_api.get("/service/duty/roster")
        async def service_duty_roster(request: Request):
            return self.presenter.present(
                await self.controller.service_duty_roster(self.caller(request)))

        @self.fast_api.post("/service/duty/notify")
        async def notify_service_duty(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.notify_service_duty(
                    self.caller(request),
                    body.get("service"),
                    body.get("subject"),
                    body.get("message"),
                    body.get("machine_ips"),
                    body.get("card") if isinstance(body.get("card"), dict) else None,
                    body.get("take") if isinstance(body.get("take"), dict) else None,
                ))

        @self.fast_api.post("/telegram/verify")
        async def telegram_verify(request: Request, body: dict = Body(...)):
            return self.presenter.present(await self.controller.telegram_verify(
                self.caller(request), body.get("telegram_username"), body.get("chat_id")))

        @self.fast_api.post("/telegram/reset-pin")
        async def telegram_reset_pin(request: Request, body: dict = Body(...)):
            return self.presenter.present(await self.controller.telegram_reset_pin(
                self.caller(request), body.get("telegram_username")))

        @self.fast_api.post("/telegram/daily-pins")
        async def telegram_daily_pins(request: Request):
            return self.presenter.present(
                await self.controller.telegram_daily_pins(self.caller(request)))

        @self.fast_api.post("/telegram/claim")
        async def claim_telegram_group(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.claim_telegram_group(self.caller(request), body))

        @self.fast_api.post("/telegram/topic")
        async def sync_telegram_topic(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.sync_telegram_topic(self.caller(request), body))

        @self.fast_api.post("/telegram/panel-message")
        async def save_telegram_panel_message(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.save_telegram_panel_message(self.caller(request), body))

        @self.fast_api.post("/telegram/keyed-message")
        async def save_telegram_keyed_message(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.save_telegram_keyed_message(self.caller(request), body))

        @self.fast_api.post("/telegram/officer")
        async def officer_snapshot(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.officer_snapshot(self.caller(request), body.get("telegram_username")))

        @self.fast_api.post("/telegram/officer/leave")
        async def officer_leave(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.officer_leave(
                    self.caller(request),
                    body.get("telegram_username"),
                    body.get("kind"),
                    body.get("ref"),
                ))

        @self.fast_api.post("/telegram/officer/unmute")
        async def officer_unmute(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.officer_unmute(
                    self.caller(request),
                    body.get("telegram_username"),
                    body.get("service"),
                    body.get("unit"),
                    body.get("category"),
                    body.get("checker"),
                ))

        @self.fast_api.post("/telegram/officer/take")
        async def officer_take(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.officer_take(
                    self.caller(request),
                    body.get("telegram_username"),
                    body.get("scope") if isinstance(body.get("scope"), dict) else {},
                ))

        @self.fast_api.post("/telegram/actor")
        async def telegram_actor(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.telegram_actor(self.caller(request), body.get("telegram_username")))

        @self.fast_api.get("/user")
        async def get_user(request: Request, id: int):
            return self.presenter.present(
                await self.controller.get_user(caller=self.caller(request), user_id=id),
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
