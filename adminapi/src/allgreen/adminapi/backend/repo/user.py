from src.mybootstrap_core_itskovichanton.orm import convert_to_real_entity
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_pyauth_itskovichanton.backend.user_repo import UserRepo
from src.mybootstrap_pyauth_itskovichanton.entities import User

from src.allgreen.adminapi.backend.entity.common import UserProfile
from src.allgreen.adminapi.backend.repo.schema import UserM, DictUserStatusM, DictUserPermissionM, \
    UserPermissionM


class DBUserRepo(UserRepo):

    def find_public(self, user_id: int) -> UserProfile | None:
        ...


@bean
class DBUserRepoImpl(DBUserRepo):

    def init(self, **kwargs):
        self._service_users: dict[str, User] = {}

    def put(self, a: User):
        # Sign-in calls put() for every account. Only accounts that are not in the
        # catalog belong here: permission checks treat this map as a service account.
        if not a.username:
            return
        if UserM.select(UserM.id).where(UserM.username == a.username).first():
            return
        self._service_users[a.username] = a

    def find(self, criteria: User) -> User:
        if not criteria.username:
            return None
        row = (UserM.select(UserM, DictUserStatusM)
               .join(DictUserStatusM, on=(DictUserStatusM.id == UserM.status))
               .where(UserM.username == criteria.username)
               .first())
        if row:
            row.permissions = self._get_user_permissions(row.id)
            # Only a catalog row is a peewee model. The decorator would also
            # rewrite the in-memory service account into an empty model, and
            # the next password check then crashes.
            return convert_to_real_entity(row)
        return self._service_users.get(criteria.username)

    def find_public(self, user_id: int) -> UserProfile | None:
        if not user_id:
            return None
        row = (UserM.select(*UserM.get_public_fields())
               .where((UserM.id == user_id) & UserM.deleted_at.is_null())
               .first())
        if not row:
            return None
        return UserProfile(
            id=row.id,
            username=row.username,
            name=row.name,
            role=row.role,
            email=row.email,
            additional_contact=row.additional_contact,
            telegram_username=row.telegram_username,
        )

    @staticmethod
    def _get_user_permissions(user_id):
        return [x.dictuserpermissionm for x in
                (UserPermissionM.select(UserPermissionM, DictUserPermissionM)
                 .join(DictUserPermissionM, on=(DictUserPermissionM.id == UserPermissionM.permission_id))
                 .where(UserPermissionM.user_id == user_id))]
