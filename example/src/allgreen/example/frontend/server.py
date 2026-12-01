import uvicorn
from fastapi import FastAPI
from src.allgreen.infra_middleware import InfraFastAPISupport
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_ioc_itskovichanton.utils import default_dataclass_field
from src.mybootstrap_mvc_fastapi_itskovichanton.presenters import JSONResultPresenterImpl
from src.mybootstrap_mvc_itskovichanton.pipeline import ActionRunner
from src.mybootstrap_mvc_itskovichanton.result_presenter import ResultPresenter

from src.allgreen.example.backend.counter import Counter


@bean(port=("server.port", int, 8090), host=("server.host", str, "0.0.0.0"))
class Server:
    infra_support: InfraFastAPISupport
    action_runner: ActionRunner
    counter: Counter
    presenter: ResultPresenter = default_dataclass_field(JSONResultPresenterImpl(exclude_unset=True))

    def init(self, **kwargs):
        self.fast_api = FastAPI(title="Allgreen example", debug=False)
        self.infra_support.mount(self.fast_api)
        self._routes()

    def start(self):
        uvicorn.run(self.fast_api, port=self.port, host=self.host)

    def _routes(self):
        @self.fast_api.post("/counter/start")
        async def start_counter():
            return self.presenter.present(await self.action_runner.run(self.counter.start))

        @self.fast_api.post("/counter/stop")
        async def stop_counter():
            return self.presenter.present(await self.action_runner.run(self.counter.stop))
