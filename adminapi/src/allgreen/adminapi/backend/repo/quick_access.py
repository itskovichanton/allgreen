from typing import Protocol

from src.mybootstrap_core_itskovichanton.orm import to_real_entity
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminapi.backend.entity.common import QuickAccess
from src.allgreen.adminapi.backend.repo.db import DB
from src.allgreen.adminapi.backend.repo.schema import QuickAccessM, UserM


class QuickAccessRepo(Protocol):

    def update(self, a: QuickAccess):
        ...

    def all(self) -> list[QuickAccess]:
        ...

    def get_by_username(self, username) -> QuickAccess:
        ...


@bean
class QuickAccessRepoImpl(QuickAccessRepo):
    db: DB

    @to_real_entity
    def get_by_username(self, username) -> QuickAccess:
        if not username:
            return
        try:
            subquery = UserM.select(UserM.id).where(UserM.username == username)
            return QuickAccessM.select(QuickAccessM).where(QuickAccessM.user == subquery)[0]
        except IndexError:
            ...

    def update(self, a: QuickAccess):
        (QuickAccessM
         .update(
            pin=a.pin,
            updated_at=a.updated_at,
        ).where(QuickAccessM.user == a.user)).execute()

    def all(self) -> list[QuickAccess]:
        return [QuickAccess(**x) for x in QuickAccessM.select(QuickAccessM).dicts()]
