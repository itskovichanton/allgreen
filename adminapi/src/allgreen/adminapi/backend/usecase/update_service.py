from datetime import date
from typing import Protocol

from peewee import IntegrityError
from src.mybootstrap_core_itskovichanton.utils import clear_singleton_cache
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, \
    ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.apis.service_api import ServiceApi
from src.allgreen.adminapi.backend.entity.common import Deploy, SearchServiceQuery, Service, \
    USER_PERMISSION_SERVICE_EDIT
from src.allgreen.adminapi.backend.repo.machine_catalog import MachineCatalogM
from src.allgreen.adminapi.backend.repo.schema import CategoryM, ServiceGroupM, ServiceM, UserServiceRolesM, database
from src.allgreen.adminapi.backend.repo.service import ServiceRepo
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase
from src.allgreen.adminapi.backend.usecase.service_duty import ServiceDutyUseCase

_TITLE_MAX = 200
_DESCRIPTION_MAX = 2000
_REPO_MAX = 500
_LONGREAD_MAX = 200_000
_TAG_MAX = 40
_TAGS_MAX = 24
_DEFAULT_GROUP = "Services"


class UpdateServiceUseCase(Protocol):

    def update(self, session: Session, body: dict) -> Service:
        ...

    def category_for(self, name: str) -> str:
        """Category code from the machine the deploy runs on. Unknown — ex."""
        ...

    def create_row(self, session: Session, name: str, title: str, description: str, repo_url: str,
                   longread: str, tags: list[str], category: str = None) -> ServiceM:
        """New catalog row in group Services. Raises IntegrityError on a used title or repository URL."""
        ...


def conflict_field(error: IntegrityError) -> str | None:
    """title or repo_url, whichever unique index refused the row."""
    detail = str(getattr(error, "orig", error))
    if "servicem_title" in detail or "(title)" in detail:
        return "title"
    if "repo_url" in detail or "gitlab_url" in detail:
        return "repo_url"
    return None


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


def conflict_message(error: IntegrityError) -> str:
    field = conflict_field(error)
    if field == "title":
        return "Title is already used by another service"
    if field == "repo_url":
        return "Repository URL is already used by another service"
    return "Title or repository URL is already used by another service"


def _category_code(value) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return "ex"
    return text[:32]


@bean
class UpdateServiceUseCaseImpl(UpdateServiceUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction
    service_repo: ServiceRepo
    service_api: ServiceApi
    service_duty_uc: ServiceDutyUseCase

    def update(self, session: Session, body: dict) -> Service:
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_SERVICE_EDIT)
        name = _text((body or {}).get("name"), 120)
        title = _text((body or {}).get("title"), _TITLE_MAX)
        description = _text((body or {}).get("description"), _DESCRIPTION_MAX)
        repo_url = _text((body or {}).get("repo_url"), _REPO_MAX)
        longread = _text((body or {}).get("longread"), _LONGREAD_MAX)
        tags = _tags((body or {}).get("tags"))
        if not name:
            raise CoreException(message="Service name is required")
        if not title:
            raise CoreException(message="Title is required")
        if not repo_url:
            raise CoreException(message="Repository URL is required")
        found = ServiceM.select(ServiceM.id).where(ServiceM.name == name).first()
        try:
            if found:
                ServiceM.update(
                    title=title,
                    description=description or None,
                    repo_url=repo_url,
                    longread=longread or None,
                    tags=tags,
                ).where(ServiceM.name == name).execute()
            else:
                self.create_row(session=session, name=name, title=title, description=description,
                                repo_url=repo_url, longread=longread, tags=tags)
        except IntegrityError as error:
            database.rollback()
            raise CoreException(message=conflict_message(error))
        clear_singleton_cache(None)
        services = self.service_repo.search_services(SearchServiceQuery(name=name, short=False)) or []
        if not services:
            raise CoreException(message="Service not found",
                                reason=ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND)
        return services[0]

    def category_for(self, name: str) -> str:
        return self._category_from_deploy(name)

    def create_row(self, session: Session, name: str, title: str, description: str, repo_url: str,
                   longread: str, tags: list[str], category: str = None) -> ServiceM:
        category = self._ensure_category(category or self._category_from_deploy(name))
        group = self._ensure_group(_DEFAULT_GROUP)
        created = ServiceM.create(
            name=name,
            title=title,
            description=description or None,
            repo_url=repo_url,
            longread=longread or None,
            tags=tags,
            deploy_name=name,
            created_at=date.today(),
            group=group.id,
            category=category.id,
        )
        user_id = getattr(getattr(session, "user", None), "id", None)
        if user_id:
            exists = (UserServiceRolesM
                      .select()
                      .where(
                          (UserServiceRolesM.service_id == created.id)
                          & (UserServiceRolesM.user_id == user_id)
                          & (UserServiceRolesM.user_role == "admin")
                      )
                      .exists())
            if not exists:
                UserServiceRolesM.create(service_id=created.id, user_id=user_id, user_role="admin")
        self.service_duty_uc.ensure_singleton(created.id)
        return created

    def _category_from_deploy(self, name: str) -> str:
        try:
            listing = self.service_api.search_deploys(Deploy(name=name), with_machines=True)
        except BaseException:
            return "ex"
        deploys = getattr(listing, "deploys", None) or []
        machines = getattr(listing, "machines", None) or {}
        for deploy in deploys:
            deploy_name = getattr(deploy, "name", None) or ""
            if str(deploy_name).strip().lower() != name.lower():
                continue
            machine = getattr(deploy, "machine", None)
            ip = ""
            if isinstance(machine, str):
                ip = machine.strip()
            elif machine is not None:
                ip = str(getattr(machine, "ip", "") or "").strip()
                code = _category_code(getattr(machine, "category", None))
                if code != "ex":
                    return code
            if ip and isinstance(machines, dict):
                known = machines.get(ip)
                if known is not None:
                    code = _category_code(getattr(known, "category", None))
                    if code != "ex":
                        return code
            if ip:
                row = MachineCatalogM.select(MachineCatalogM.category).where(MachineCatalogM.ip == ip).first()
                if row and row.category:
                    return _category_code(row.category)
        return "ex"

    @staticmethod
    def _ensure_group(name: str) -> ServiceGroupM:
        group, _ = ServiceGroupM.get_or_create(name=name)
        return group

    @staticmethod
    def _ensure_category(code: str) -> CategoryM:
        code = _category_code(code)
        category = CategoryM.select().where(CategoryM.strid == code).first()
        if category:
            return category
        label = code.upper() if len(code) <= 3 else code.capitalize()
        category, _ = CategoryM.get_or_create(strid=code, defaults={"name": label})
        return category
