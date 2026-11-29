import datetime
import json
from dataclasses import dataclass

from src.allgreen.apis.common.hc.backend.hc import HealthCheckUsecase
from src.mybootstrap_core_itskovichanton.redis_service import RedisService
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.serviceapi.backend.entity.common import Deploy, HealthcheckResult
from src.allgreen.serviceapi.backend.usecase.deploy_actions import DeployControllerUseCase, DEPLOY_ACTION_RESTART
from src.allgreen.serviceapi.common.events import EVENT_DEPLOY_HEALTHCHECK_BAD, add_event

_BACKOFF_BASE_SEC = 60
_BACKOFF_MAX_SEC = 30 * 60


@dataclass
class _RestartStat:
    count: int = 2
    at: str = None
    last_elapsed: int = None
    min_elapsed: int = None


def _backoff_sec(restarts_done: int) -> int:
    """60s, 120s, 240s, then 10 minutes."""
    if restarts_done <= 0:
        return 0
    step = min(restarts_done - 1, 100)
    return min(_BACKOFF_MAX_SEC, _BACKOFF_BASE_SEC * (2 ** step))


@bean
class DeployReanimatorUseCase:
    list_controller_uc: DeployControllerUseCase
    hc: HealthCheckUsecase
    rds: RedisService

    def _on_healthcheck_failed(self, deploy: Deploy, healthcheck_result: HealthcheckResult):
        nv = self._last_restarts.get(deploy.systemd_name) or _RestartStat()
        if nv.at:
            nv.last_elapsed = (datetime.datetime.now() - datetime.datetime.fromisoformat(nv.at)).total_seconds()
            nv.min_elapsed = _backoff_sec(nv.count)
            self._last_restarts.set(deploy.systemd_name, nv)
            if nv.last_elapsed < nv.min_elapsed:
                return
        nv.at = datetime.datetime.now().isoformat()
        nv.count += 1
        self._last_restarts.set(deploy.systemd_name, nv)
        self.list_controller_uc.execute(deploy=deploy, action=DEPLOY_ACTION_RESTART,
                                        machine=deploy.machine)

    def init(self, **kwargs):
        self._last_restarts = self.rds.make_map(value_class=_RestartStat, hname="deploy_reanimator")
        add_event(self._on_healthcheck_failed, EVENT_DEPLOY_HEALTHCHECK_BAD)
        self.hc.get_health().add_check(self._deploy_reanimator_stats)

    def _deploy_reanimator_stats(self):
        return True, json.dumps(
            [
                {"deploy": d,
                 "last-restart": v.at,
                 "restarts": v.count,
                 "comment": f'min-elapsed={v.min_elapsed}, fact-elapsed={v.last_elapsed}',
                 } for d, v in
                self._last_restarts.get_all().items()
            ]
        )

    def reset_stats(self, deploy_systemd_name):
        self._last_restarts.delete(deploy_systemd_name)
