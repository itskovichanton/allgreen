import uvicorn
from fastapi import FastAPI, Body, Query
from src.allgreen.apis.common.hc.frontend.support import HealthcheckFastAPISupport
from src.allgreen.infra_middleware import InfraFastAPISupport
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.metrics_export import MetricsExporter
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_ioc_itskovichanton.utils import default_dataclass_field
from src.mybootstrap_mvc_fastapi_itskovichanton.error_handler import ErrorHandlerFastAPISupport
from src.mybootstrap_mvc_fastapi_itskovichanton.presenters import BytesResultPresenterImpl, JSONResultPresenterImpl
from src.mybootstrap_mvc_itskovichanton.result_presenter import ResultPresenter
from src.mybootstrap_pyauth_itskovichanton.frontend.utils import get_caller_from_request
from starlette.requests import Request

from src.allgreen.serviceapi.frontend.controller import Controller


@bean(port=("server.port", int, 8081), host=("server.host", str, "0.0.0.0"))
class Server:
    error_handler_fast_api_support: ErrorHandlerFastAPISupport
    healthcheck_support: HealthcheckFastAPISupport
    presenter: ResultPresenter = default_dataclass_field(JSONResultPresenterImpl(exclude_unset=True, to_dict=False))
    file_presenter: BytesResultPresenterImpl = default_dataclass_field(BytesResultPresenterImpl())
    controller: Controller
    logger_service: LoggerService
    infra_support: InfraFastAPISupport
    me: MetricsExporter

    def init(self, **kwargs):
        self.fast_api = self.init_fast_api()
        self.add_routes()

    def start(self):
        uvicorn.run(self.fast_api, port=self.port, host=self.host)

    def init_fast_api(self) -> FastAPI:
        r = FastAPI(title='Allgreen service API', debug=False)
        self.error_handler_fast_api_support.mount(r)
        self.infra_support.mount(r)
        return r

    def add_routes(self):
        @self.fast_api.post("/deploy/list")
        async def list_deploys(request: Request, kwargs: dict):
            return self.presenter.present(await self.controller.list_deploys(**kwargs))

        @self.fast_api.get("/links")
        async def service_links(request: Request):
            return self.presenter.present(await self.controller.service_links())

        @self.fast_api.get("/machine/status")
        async def machine_status(request: Request, ip: str = None):
            return self.presenter.present(await self.controller.machine_status(ip or None))

        @self.fast_api.get("/internal/checklist-window")
        async def checklist_window(request: Request, started_at: str = ""):
            return self.presenter.present(
                await self.controller.checklist_window(started_at, request.headers.get("Authorization")))

        @self.fast_api.get("/internal/health-window")
        async def health_window(request: Request, started_at: str = ""):
            return self.presenter.present(
                await self.controller.health_window(started_at, request.headers.get("Authorization")))

        @self.fast_api.post("/internal/service-info-sync")
        async def service_info_sync(request: Request, body: dict = Body(...)):
            return self.presenter.present(
                await self.controller.trigger_service_info_sync(body, request.headers.get("Authorization")))

        @self.fast_api.post("/machine/reboot")
        async def reboot_machine(request: Request, ip: str):
            return self.presenter.present(await self.controller.reboot_machine(ip))

        @self.fast_api.get("/healthcheck/machines")
        async def health_machines(request: Request, service: str = ""):
            return self.presenter.present(await self.controller.service_machines(service))

        @self.fast_api.get("/healthcheck/settings")
        async def health_settings(request: Request):
            return self.presenter.present(await self.controller.health_settings())

        @self.fast_api.post("/healthcheck/settings")
        async def apply_health_settings(request: Request, body: dict = Body(...)):
            return self.presenter.present(await self.controller.apply_health_settings(body))

        @self.fast_api.get("/healthcheck/settings/{service}")
        async def service_health_settings(request: Request, service: str):
            return self.presenter.present(await self.controller.service_health_settings(service))

        @self.fast_api.post("/healthcheck/settings/{service}")
        async def apply_service_health_settings(request: Request, service: str, body: dict = Body(...)):
            return self.presenter.present(await self.controller.apply_service_health_settings(service, body))

        @self.fast_api.post("/healthcheck/run")
        async def run_healthchecks(request: Request):
            return self.presenter.present(
                await self.controller.run_healthchecks(request.headers.get("Authorization")),
            )

        @self.fast_api.post("/healthcheck/run/{service}")
        async def run_service_healthcheck(request: Request, service: str):
            return self.presenter.present(
                await self.controller.run_service_healthcheck(service, request.headers.get("Authorization")),
            )

        @self.fast_api.post("/healthcheck/enabled")
        async def set_service_healthcheck(request: Request, body: dict = Body(...)):
            return self.presenter.present(await self.controller.set_service_healthcheck(body))

        @self.fast_api.get("/deploy/{action}")
        async def execute_action_on_deploy(request: Request, deploy_name: str, action: str, machine: str,
                                           actor: str | None = None, reason: str | None = None):
            return self.presenter.present(
                await self.controller.execute_action_on_deploy(deploy_name, action, machine, actor, reason),
            )

        @self.fast_api.get("/deploy-url/get_internal_url")
        async def get_internal_url(request: Request, url: str):
            return self.presenter.present(await self.controller.get_internal_url(url))

        @self.fast_api.get("/webhook/sentry")
        async def webhook_sentry(request: Request, r: dict):
            return self.presenter.present(await self.controller.process_sentry_webhook(r))

        @self.fast_api.get("/checklistapp/get_items")
        async def check_list_app_items(request: Request, errors_only: bool = False):
            return self.presenter.present(
                await self.controller.get_checklistapp_items(
                    caller=get_caller_from_request(request),
                    auth=request.headers.get("Authorization"),
                    errors_only=errors_only,
                ),
            )

        @self.fast_api.get("/checklistapp/history")
        async def checklist_history(request: Request, day: str):
            return self.presenter.present(
                await self.controller.checklist_history(
                    caller=get_caller_from_request(request),
                    auth=request.headers.get("Authorization"),
                    day=day,
                ),
            )

        @self.fast_api.get("/checklistapp/service-history")
        async def service_history(request: Request, service: str = "", category: str = "", day: str = "",
                                  tz: str = "", kind: str = ""):
            return self.presenter.present(
                await self.controller.service_history(
                    caller=get_caller_from_request(request),
                    auth=request.headers.get("Authorization"),
                    service=service,
                    category=category,
                    day=day,
                    tz=tz,
                    kind=kind,
                ),
            )

        @self.fast_api.get("/checklistapp/service-history-snapshot")
        async def service_history_snapshot(request: Request, service: str = "", category: str = "", day: str = "",
                                           tz: str = "", kind: str = "", fmt: str = Query("", alias="format")):
            r = await self.controller.service_history_snapshot(
                caller=get_caller_from_request(request),
                auth=request.headers.get("Authorization"),
                service=service,
                category=category,
                day=day,
                tz=tz,
                kind=kind,
                format=fmt,
            )
            snapshot = r.result
            if r.error or snapshot is None:
                return self.presenter.present(r)
            r.result = snapshot.content
            return self.file_presenter.present(r, headers=snapshot.headers(), mime_type=snapshot.media_type)

        @self.fast_api.post("/user/auth_with_pin")
        async def login_with_pin(request: Request, username: str = Body(...), pin: str = Body(...)):
            return self.presenter.present(
                await self.controller.auth_with_pin(caller=get_caller_from_request(request),
                                                    username=username, pin=pin),
            )
