from typing import Protocol

from src.mybootstrap_core_itskovichanton.orm import to_real_entity
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminapi.backend.entity.common import Category
from src.allgreen.adminapi.backend.repo.schema import CategoryM


class CategoryRepo(Protocol):

    def all(self) -> list[Category]:
        ...


@bean
class CategoryRepoImpl(CategoryRepo):

    @to_real_entity
    def all(self) -> list[Category]:
        return CategoryM.select(CategoryM)
