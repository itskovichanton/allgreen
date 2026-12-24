import uvicorn
from fastapi import Body, FastAPI
from src.allgreen.infra_middleware import HTTP_LOG_EXCLUSIONS, InfraFastAPISupport
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_ioc_itskovichanton.utils import default_dataclass_field
from src.mybootstrap_mvc_fastapi_itskovichanton.error_handler import ErrorHandlerFastAPISupport
from src.mybootstrap_mvc_fastapi_itskovichanton.middleware_logging import HTTPLoggingMiddleware
from src.mybootstrap_mvc_fastapi_itskovichanton.presenters import JSONResultPresenterImpl
from src.mybootstrap_mvc_itskovichanton.result_presenter import ResultPresenter
from starlette.requests import Request

from src.allgreen.alerts.backend.usecase.alerts import Alert, Platform
from src.allgreen.alerts.frontend.controller import Controller


@bean(port=("server.port", int, 8084), host=("server.host", str, "0.0.0.0"))
class Server:
    error_handler_fast_api_support: ErrorHandlerFastAPISupport
    presenter: ResultPresenter = default_dataclass_field(JSONResultPresenterImpl(exclude_unset=True))
    controller: Controller
    logger_service: LoggerService
    infra_support: InfraFastAPISupport

    def init(self, **kwargs):
        self.fast_api = self.init_fast_api()
        self.add_routes()

    def start(self):
        uvicorn.run(self.fast_api, port=self.port, host=self.host)

    def init_fast_api(self) -> FastAPI:
        r = FastAPI(title='Allgreen alerts', debug=False)
        self.infra_support.mount(r)
        r.add_middleware(HTTPLoggingMiddleware,
                         encoding="utf-8",
                         excluded_paths=HTTP_LOG_EXCLUSIONS,
                         logger=self.logger_service.get_file_logger("http"))
        return r

    def add_routes(self):
        @self.fast_api.post("/telegram/post")
        async def post_telegram(request: Request, alert: Alert, platforms: list[Platform] = None):
            return self.presenter.present(await self.controller.post(alert, platforms))

        @self.fast_api.post("/telegram/dm")
        async def telegram_dm(body: dict = Body(...)):
            card = body.get("card") if isinstance(body.get("card"), dict) else None
            take = body.get("take") if isinstance(body.get("take"), dict) else None
            return self.presenter.present(
                await self.controller.dm(body.get("chat_id"), body.get("text") or "", card, take))

        @self.fast_api.post("/telegram/dm-document")
        async def telegram_dm_document(body: dict = Body(...)):
            return self.presenter.present(await self.controller.dm_document(
                body.get("chat_id"),
                body.get("text") or "",
                body.get("filename") or "",
                body.get("document_base64") or "",
            ))
