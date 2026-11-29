from dataclasses import dataclass
from typing import Protocol

from fastcore.parallel import threaded
from src.mybootstrap_core_itskovichanton.batcher import AbstractTransport
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.queue.rabbitmq.consumer import RabbitMQConsumer, unmarshal_pickle
from src.mybootstrap_core_itskovichanton.utils import singleton
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.serviceapi.backend.entity.common import HealthcheckResult
from src.allgreen.serviceapi.backend.repo.healthcheck import HealthcheckRepo
from src.allgreen.serviceapi.common.events import event_bus, EVENT_DEPLOY_ERRORS_RECEIVED


class ErrHook(Protocol):
    ...


@dataclass
class _Config:
    host: str = ""
    port: int = 5672
    username: str = None
    password: str = None
    queue_name: str = "app-errors"
    accept_all: bool = True


@bean(cfg=("err_hook", _Config, _Config()))
class ErrHookRabbitmqImpl(ErrHook, AbstractTransport):
    logger_service: LoggerService
    hc_repo: HealthcheckRepo

    def init(self, **kwargs):
        # An empty host means error collection is off. The process still serves the API.
        if not (self.cfg.host or "").strip():
            self._err_consumer = None
            return
        self._err_consumer = RabbitMQConsumer(host=self.cfg.host, port=self.cfg.port, username=self.cfg.username,
                                              password=self.cfg.password, unmarshaller=unmarshal_pickle)
        self._start_consuming_errors()

    @threaded
    def _start_consuming_errors(self):
        for e in self._err_consumer.stream(queue_name=self.cfg.queue_name):
            self._process_incoming_msgs(e.entries)

    @singleton
    def _get_healthcheck(self, systemd_unit: str) -> HealthcheckResult | None:
        if not systemd_unit:
            return
        if not systemd_unit.endswith(".service"):
            systemd_unit += ".service"
        hc = self.hc_repo.list([systemd_unit])
        if hc:
            return hc[0]

    def _process_incoming_msgs(self, errs: list[dict]):
        for e in errs:
            sender = e['from']
            hc = self._get_healthcheck(sender["systemd-unit"])
            if hc and sender and not self._ignore_error(e, hc):
                event_bus.emit(EVENT_DEPLOY_ERRORS_RECEIVED, sender=sender, data=e['data'], project=hc,
                               threads=True)

    def _ignore_error(self, e: dict, hc: HealthcheckResult):
        if self.cfg.accept_all:
            return False
        sender = str(e['from'])
        if "prod" not in sender:
            return True
        data = e['data']
        if data:
            data = str(data).upper()
            # Uppercased payload fragments. The two escaped phrases are maintenance
            # notices that used to arrive in Russian; per-service ignore_by_substr
            # is the place to add more.
            return (any(word in data for word in (
                "COREEX",
                "\u041e\u0411\u041d\u041e\u0412",
                "\u0422\u0415\u0425\u041d\u0418\u0427\u0415\u0421\u041a\u0418\u0419 \u041f\u0415\u0420\u0415\u0420\u042b\u0412",
                "RDB$DATABASE",
            )) or (hc and hc.is_ignored(data)))
