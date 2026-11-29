from typing import Protocol

from src.mybootstrap_core_itskovichanton.orm import to_real_entity
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminapi.backend.entity.common import Country
from src.allgreen.adminapi.backend.repo.schema import CountryM


class CountryRepo(Protocol):

    def all(self) -> list[Country]:
        ...


@bean
class CountryRepoImpl(CountryRepo):

    @to_real_entity
    def all(self) -> list[Country]:
        return CountryM.select(CountryM)
