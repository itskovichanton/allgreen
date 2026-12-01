from typing import Protocol

from src.mybootstrap_core_itskovichanton.orm import to_real_entity
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminapi.backend.entity.common import UserPermission
from src.allgreen.adminapi.backend.repo.schema import DictUserPermissionM, \
    UserPermissionM


class UserPermissionRepo(Protocol):

    def has_permission(self, account_id, *args) -> bool:
        ...

    def names(self, user_id) -> list[str]:
        ...

    def get_permissions(self, user_id):
        ...

    def all(self) -> list[UserPermission]:
        ...


@bean
class UserPermissionRepoImpl(UserPermissionRepo):

    @to_real_entity
    def all(self):
        return DictUserPermissionM.select(DictUserPermissionM)

    def has_permission(self, account_id, *args) -> bool:
        return (UserPermissionM.select(UserPermissionM, DictUserPermissionM)
                .join(DictUserPermissionM, on=(DictUserPermissionM.id == UserPermissionM.permission_id))
                .where((UserPermissionM.user_id == account_id) & (DictUserPermissionM.name << args)).count()) == len(args)

    def names(self, user_id) -> list[str]:
        rows = (DictUserPermissionM
                .select(DictUserPermissionM.name)
                .join(UserPermissionM, on=(UserPermissionM.permission_id == DictUserPermissionM.id))
                .where(UserPermissionM.user_id == user_id))
        return [row.name for row in rows]
    #
    # @to_real_entity
    # def get_permissions(self, account_id):
    #     return [x.dictuserpermissionm for x in
    #             (UserPermissionM.select(UserPermissionM, DictUserPermissionM)
    #              .join(DictUserPermissionM, on=(DictUserPermissionM.id == UserPermissionM.permission_id))
    #              .where(UserPermissionM.user_id == account_id))]
