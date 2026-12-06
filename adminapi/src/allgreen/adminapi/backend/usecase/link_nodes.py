"""Hand-written labels for cards on the Links graph. Stored in public.nodes."""

from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, ERR_REASON_VALIDATION
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.entity.common import USER_PERMISSION_EDIT_LINK_NODES
from src.allgreen.adminapi.backend.repo.machine_catalog import service_database
from src.allgreen.adminapi.backend.repo.schema import UserM
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase

_PLACE_MAX = 500
_TITLE_MAX = 200
_ENV_MAX = 40


class LinkNodesUseCase(Protocol):

    def save(self, session: Session, body: dict) -> dict:
        ...

    def clear(self, session: Session, place: str) -> dict:
        ...

    def authors(self, session: Session) -> list[dict]:
        ...


def _clean(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _require_place(body: dict) -> str:
    place = _clean(body.get("place") if isinstance(body, dict) else None)
    if not place:
        raise CoreException(message="Address is required", reason=ERR_REASON_VALIDATION)
    if len(place) > _PLACE_MAX:
        raise CoreException(message="Address is too long", reason=ERR_REASON_VALIDATION)
    return place


@bean
class LinkNodesUseCaseImpl(LinkNodesUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction

    def _session(self, session: Session) -> Session:
        return self.get_user_action.run(session)

    def save(self, session: Session, body: dict) -> dict:
        session = self._session(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_EDIT_LINK_NODES)
        body = body if isinstance(body, dict) else {}
        place = _require_place(body)
        title = _clean(body.get("title"))
        env = _clean(body.get("env")).lower()
        if len(title) > _TITLE_MAX:
            raise CoreException(message="Title is too long", reason=ERR_REASON_VALIDATION)
        if len(env) > _ENV_MAX:
            raise CoreException(message="Environment is too long", reason=ERR_REASON_VALIDATION)
        author_id = self._author_id(body.get("author_id"))
        if not title and not env and author_id is None:
            return self._delete(place)
        self._write(place, title or None, env or None, author_id)
        return self._row(place, title, env, author_id)

    def clear(self, session: Session, place: str) -> dict:
        session = self._session(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_EDIT_LINK_NODES)
        place = _require_place({"place": place})
        return self._delete(place)

    def authors(self, session: Session) -> list[dict]:
        session = self._session(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_EDIT_LINK_NODES)
        rows = (UserM.select(UserM.id, UserM.username, UserM.name, UserM.email, UserM.telegram_username, UserM.role)
                .where(UserM.deleted_at.is_null())
                .order_by(UserM.name, UserM.username))
        return [
            {
                "id": row.id,
                "username": row.username,
                "name": row.name,
                "email": row.email,
                "telegram_username": row.telegram_username,
                "role": row.role,
            }
            for row in rows
        ]

    def _author_id(self, raw) -> int | None:
        if raw is None or raw == "":
            return None
        try:
            author_id = int(raw)
        except (TypeError, ValueError):
            raise CoreException(message="Author must be a user", reason=ERR_REASON_VALIDATION) from None
        if author_id <= 0:
            raise CoreException(message="Author must be a user", reason=ERR_REASON_VALIDATION)
        row = UserM.select(UserM.id).where((UserM.id == author_id) & UserM.deleted_at.is_null()).first()
        if row is None:
            raise CoreException(message="Author was not found", reason=ERR_REASON_VALIDATION)
        return author_id

    def _write(self, place: str, title: str | None, env: str | None, author_id: int | None):
        service_database.connect(reuse_if_open=True)
        with service_database.atomic():
            service_database.execute_sql(
                """
                insert into public.nodes (place, author, title, env)
                values (%s, %s, %s, %s)
                on conflict (place) do update
                    set author = excluded.author,
                        title = excluded.title,
                        env = excluded.env
                """,
                (place, author_id, title, env),
            )

    def _delete(self, place: str) -> dict:
        service_database.connect(reuse_if_open=True)
        with service_database.atomic():
            service_database.execute_sql("delete from public.nodes where place = %s", (place,))
        return {"place": place, "cleared": True}

    def _row(self, place: str, title: str, env: str, author_id: int | None) -> dict:
        author = None
        if author_id:
            row = UserM.get_or_none(UserM.id == author_id)
            if row is not None:
                author = {
                    "id": row.id,
                    "username": row.username,
                    "name": row.name,
                    "email": row.email,
                    "telegram_username": row.telegram_username,
                    "role": row.role,
                }
        return {
            "place": place,
            "title": title or None,
            "env": env or None,
            "author_id": author_id,
            "author": author,
        }
