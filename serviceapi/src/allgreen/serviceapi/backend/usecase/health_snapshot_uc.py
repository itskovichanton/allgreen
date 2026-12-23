from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.serviceapi.backend.usecase.checklistapp import CheckListAppBackendUseCase
from src.allgreen.serviceapi.backend.usecase.health_snapshot import HealthSnapshot, build_snapshot


class HealthSnapshotUseCase(Protocol):

    def snapshot(self, args: dict) -> HealthSnapshot:
        """args: auth, service, category, day, tz, kind (as service_history) plus format pdf|html."""


@bean
class HealthSnapshotUseCaseImpl(HealthSnapshotUseCase):
    checklist_app_uc: CheckListAppBackendUseCase

    def snapshot(self, args: dict) -> HealthSnapshot:
        # service_history validates the JWT, the day, the timezone and the service.
        return build_snapshot(self.checklist_app_uc.service_history, args)
