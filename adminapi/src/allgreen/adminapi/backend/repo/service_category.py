from typing import Protocol

from src.mybootstrap_core_itskovichanton.orm import to_real_entity
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminapi.backend.entity.common import ServiceCategory
from src.allgreen.adminapi.backend.repo.schema import ServiceCategoryM


class ServiceCategoryRepo(Protocol):

    def all(self) -> list[ServiceCategory]:
        ...


@bean
class ServiceCategoryRepoImpl(ServiceCategoryRepo):

    @to_real_entity
    def all(self) -> list[ServiceCategory]:
        return ServiceCategoryM.select(ServiceCategoryM)
