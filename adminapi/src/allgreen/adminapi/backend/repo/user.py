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
        # Password is kept even for a catalog row: the users table has no password
        # column, and Basic auth (healthcheck, restarts) still has to log in.
        # A catalog id stays an int, so permission checks do not treat it as a
        # bypass service account.
        if not a.username:
            return
        catalog = UserM.select(UserM.id).where(UserM.username == a.username).first()
        if a.password or not catalog:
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
            user = convert_to_real_entity(row)
            cached = self._service_users.get(criteria.username)
            if cached and cached.password and not getattr(user, "password", None):
                user.password = cached.password
            return user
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
