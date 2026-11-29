from typing import Protocol

from src.mybootstrap_core_itskovichanton.utils import singleton
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, \
    ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.apis.service_api import ServiceApi
from src.allgreen.adminapi.backend.entity.common import SearchServiceQuery, USER_PERMISSION_READ_DEPLOYS, Deploy, DeployListing
from src.allgreen.adminapi.backend.repo.service import ServiceRepo
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase


class SearchDeploysUseCase(Protocol):

    def search(self, session: Session, filter: Deploy, with_healthcheck=False, with_machines=False,
               with_syslog_problems=False) -> DeployListing:
        ...

    def search_one(self, session: Session, filter: Deploy) -> DeployListing:
        ...


@bean
class SearchDeploysUseCaseImpl(SearchDeploysUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction
    service_api: ServiceApi
    service_repo: ServiceRepo

    def search(self, session: Session, filter: Deploy, with_healthcheck=False, with_machines=False,
               with_syslog_problems=False) -> DeployListing:
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_READ_DEPLOYS)
        deploys = self.service_api.search_deploys(filter, with_healthcheck, with_machines, with_syslog_problems)
        services = self._get_services()
        if services:
            services = {s.name: s for s in services}
            for deploy in deploys.deploys:
                deploy.service = services.get(deploy.name)
        return deploys

    def search_one(self, session: Session, filter: Deploy) -> DeployListing:
        deploys_listing = self.search(session, filter)

        if not deploys_listing:
            raise CoreException(message="no deploys found",
                                reason=ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND)
        if len(deploys_listing.deploys) != 1:
            raise CoreException(message="exactly one deploy is required")

        return deploys_listing

    @singleton(ttl=300)
    def _get_services(self):
        return self.service_repo.search_services(SearchServiceQuery(short=False))
