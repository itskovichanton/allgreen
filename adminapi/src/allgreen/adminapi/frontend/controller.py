import dacite
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.pipeline import ActionRunner
from src.mybootstrap_pyauth_itskovichanton.entities import Caller

from src.allgreen.adminapi.backend.entity.common import SearchServiceQuery, Deploy
from src.allgreen.adminapi.backend.usecase.execute_deploy_action import ExecuteDeployActionUseCase
from src.allgreen.adminapi.backend.usecase.get_commons import GetCommonsUseCase
from src.allgreen.adminapi.backend.usecase.get_machine_team import GetMachineTeamUseCase
from src.allgreen.adminapi.backend.usecase.get_service_team import GetServiceTeamUseCase
from src.allgreen.adminapi.backend.usecase.get_user import GetUserUseCase
from src.allgreen.adminapi.backend.usecase.quick_access import QuickAccessUseCase
from src.allgreen.adminapi.backend.usecase.search_deploys import SearchDeploysUseCase
from src.allgreen.adminapi.backend.usecase.search_services import SearchServicesUseCase
from src.allgreen.adminapi.backend.usecase.service_files import ServiceFilesUseCase


@bean
class Controller:
    action_runner: ActionRunner
    search_services_uc: SearchServicesUseCase
    get_commons_uc: GetCommonsUseCase
    get_service_team_uc: GetServiceTeamUseCase
    get_machine_team_uc: GetMachineTeamUseCase
    search_deploys_uc: SearchDeploysUseCase
    service_files_uc: ServiceFilesUseCase
    execute_deploy_action_uc: ExecuteDeployActionUseCase
    quick_access_uc: QuickAccessUseCase
    get_user_uc: GetUserUseCase

    async def get_commons(self, caller: Caller):
        return await self.action_runner.run(self.get_commons_uc.get,
                                            call={"session": caller.session}, unbox_call=True)

    async def search_services(self, caller: Caller, query: SearchServiceQuery):
        return await self.action_runner.run(self.search_services_uc.search,
                                            call={"session": caller.session, "q": query}, unbox_call=True)

    async def get_service_team(self, caller: Caller, service):
        return await self.action_runner.run(self.get_service_team_uc.get,
                                            call={"session": caller.session, "service": service}, unbox_call=True)

    async def get_machine_team(self, caller: Caller, ip):
        return await self.action_runner.run(self.get_machine_team_uc.get,
                                            call={"session": caller.session, "ip": ip}, unbox_call=True)

    async def search_deploys(self, caller: Caller, **kwargs):
        kwargs = kwargs or {}
        kwargs["session"] = caller.session
        kwargs["filter"] = dacite.from_dict(data=kwargs["filter"], data_class=Deploy)
        return await self.action_runner.run(self.search_deploys_uc.search, call=kwargs, unbox_call=True)

    async def execute_action_on_deploy(self, caller: Caller, deploy_name: str, action: str, machine: str):
        def execute_action(arg):
            return self.execute_deploy_action_uc.execute(caller.session, Deploy(systemd_name=deploy_name), action,
                                                         machine)

        return await self.action_runner.run(execute_action)

    async def list_service_files(self, caller: Caller, service: str):
        return await self.action_runner.run(self.service_files_uc.list_files,
                                            call={"session": caller.session, "service": service}, unbox_call=True)

    async def download_service_file(self, caller: Caller, service: str, name: str):
        return await self.action_runner.run(self.service_files_uc.file_path,
                                            call={"session": caller.session, "service": service, "name": name},
                                            unbox_call=True)

    async def get_user(self, caller: Caller, user_id: int):
        return await self.action_runner.run(self.get_user_uc.get,
                                            call={"session": caller.session, "user_id": user_id}, unbox_call=True)

    async def login_with_pin(self, username, pin: str):
        def exec(arg):
            return self.quick_access_uc.check_pin(username, pin)

        return await self.action_runner.run(exec)

    async def validate_token(self, token: str):
        def exec(arg):
            return self.quick_access_uc.validate_token(token)

        return await self.action_runner.run(exec)
