from typing import Protocol

from src.mybootstrap_core_itskovichanton.orm import to_real_entity
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminapi.backend.entity.common import ServiceGroup
from src.allgreen.adminapi.backend.repo.schema import ServiceGroupM


class ServiceGroupRepo(Protocol):

    def all(self) -> list[ServiceGroup]:
        ...


@bean
class ServiceGroupRepoImpl(ServiceGroupRepo):

    @to_real_entity
    def all(self) -> list[ServiceGroup]:
        return ServiceGroupM.select(ServiceGroupM)
