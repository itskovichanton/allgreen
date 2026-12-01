from typing import Protocol

from peewee import IntegrityError
from src.mybootstrap_core_itskovichanton.utils import clear_singleton_cache
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, \
    ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.entity.common import SearchServiceQuery, Service, USER_PERMISSION_SERVICE_EDIT
from src.allgreen.adminapi.backend.repo.schema import ServiceM
from src.allgreen.adminapi.backend.repo.service import ServiceRepo
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase

_TITLE_MAX = 200
_DESCRIPTION_MAX = 2000
_REPO_MAX = 500
_LONGREAD_MAX = 200_000
_TAG_MAX = 40
_TAGS_MAX = 24


class UpdateServiceUseCase(Protocol):

    def update(self, session: Session, body: dict) -> Service:
        ...


def _text(value, limit: int) -> str:
    text = str(value or "").replace("\r\n", "\n").strip()
    if len(text) > limit:
        raise CoreException(message=f"Text is longer than {limit} characters")
    return text


def _tags(value) -> list[str]:
    raw = value if isinstance(value, list) else str(value or "").split(",")
    tags: list[str] = []
    for item in raw:
        tag = str(item or "").strip()
        if not tag:
            continue
        if len(tag) > _TAG_MAX or any(ch.isspace() for ch in tag):
            raise CoreException(message="Each tag is one word, up to 40 characters")
        if tag not in tags:
            tags.append(tag)
    if len(tags) > _TAGS_MAX:
        raise CoreException(message=f"A service can have at most {_TAGS_MAX} tags")
    return tags


@bean
class UpdateServiceUseCaseImpl(UpdateServiceUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction
    service_repo: ServiceRepo

    def update(self, session: Session, body: dict) -> Service:
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_SERVICE_EDIT)
        name = _text((body or {}).get("name"), 120)
        title = _text((body or {}).get("title"), _TITLE_MAX)
        description = _text((body or {}).get("description"), _DESCRIPTION_MAX)
        repo_url = _text((body or {}).get("repo_url"), _REPO_MAX)
        longread = _text((body or {}).get("longread"), _LONGREAD_MAX)
        if not name:
            raise CoreException(message="Service name is required")
        if not title:
            raise CoreException(message="Title is required")
        if not repo_url:
            raise CoreException(message="Repository URL is required")
        found = ServiceM.select(ServiceM.id).where(ServiceM.name == name).first()
        if not found:
            raise CoreException(message="Service not found",
                                reason=ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND)
        try:
            ServiceM.update(
                title=title,
                description=description or None,
                repo_url=repo_url,
                longread=longread or None,
                tags=_tags((body or {}).get("tags")),
            ).where(ServiceM.name == name).execute()
        except IntegrityError:
            raise CoreException(message="Title or repository URL is already used by another service")
        clear_singleton_cache(None)
        services = self.service_repo.search_services(SearchServiceQuery(name=name, short=False)) or []
        if not services:
            raise CoreException(message="Service not found",
                                reason=ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND)
        return services[0]
