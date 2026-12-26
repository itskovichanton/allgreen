import dacite
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.pipeline import ActionRunner
from src.mybootstrap_pyauth_itskovichanton.entities import Caller

from src.allgreen.adminapi.backend.entity.common import SearchServiceQuery, Deploy
from src.allgreen.adminapi.backend.usecase.daily_report import DailyReportUseCase
from src.allgreen.adminapi.backend.usecase.execute_deploy_action import ExecuteDeployActionUseCase
from src.allgreen.adminapi.backend.usecase.get_commons import GetCommonsUseCase
from src.allgreen.adminapi.backend.usecase.get_machine_team import GetMachineTeamUseCase
from src.allgreen.adminapi.backend.usecase.get_service_team import GetServiceTeamUseCase
from src.allgreen.adminapi.backend.usecase.get_user import GetUserUseCase
from src.allgreen.adminapi.backend.usecase.machine_duty import MachineDutyUseCase
from src.allgreen.adminapi.backend.usecase.officer_bot import OfficerBotUseCase
from src.allgreen.adminapi.backend.usecase.service_duty import ServiceDutyUseCase
from src.allgreen.adminapi.backend.usecase.machine_status import MachineStatusUseCase
from src.allgreen.adminapi.backend.usecase.manage_machines import ManageMachinesUseCase
from src.allgreen.adminapi.backend.usecase.manage_users import ManageUsersUseCase
from src.allgreen.adminapi.backend.usecase.system_settings import SystemSettingsUseCase
from src.allgreen.adminapi.backend.usecase.quick_access import QuickAccessUseCase
from src.allgreen.adminapi.backend.usecase.search_deploys import SearchDeploysUseCase
from src.allgreen.adminapi.backend.usecase.search_services import SearchServicesUseCase
from src.allgreen.adminapi.backend.usecase.service_health_settings import ServiceHealthSettingsUseCase
from src.allgreen.adminapi.backend.usecase.service_contacts import ServiceContactsUseCase
from src.allgreen.adminapi.backend.usecase.service_files import ServiceFilesUseCase
from src.allgreen.adminapi.backend.usecase.service_info_sync import ServiceInfoSyncUseCase
from src.allgreen.adminapi.backend.usecase.link_nodes import LinkNodesUseCase
from src.allgreen.adminapi.backend.usecase.service_links import ServiceLinksUseCase
from src.allgreen.adminapi.backend.usecase.update_service import UpdateServiceUseCase


@bean
class Controller:
    action_runner: ActionRunner
    search_services_uc: SearchServicesUseCase
    get_commons_uc: GetCommonsUseCase
    get_service_team_uc: GetServiceTeamUseCase
    get_machine_team_uc: GetMachineTeamUseCase
    search_deploys_uc: SearchDeploysUseCase
    service_files_uc: ServiceFilesUseCase
    service_links_uc: ServiceLinksUseCase
    service_contacts_uc: ServiceContactsUseCase
    service_info_sync_uc: ServiceInfoSyncUseCase
    link_nodes_uc: LinkNodesUseCase
    execute_deploy_action_uc: ExecuteDeployActionUseCase
    quick_access_uc: QuickAccessUseCase
    get_user_uc: GetUserUseCase
    manage_users_uc: ManageUsersUseCase
    manage_machines_uc: ManageMachinesUseCase
    machine_status_uc: MachineStatusUseCase
    machine_duty_uc: MachineDutyUseCase
    service_duty_uc: ServiceDutyUseCase
    officer_bot_uc: OfficerBotUseCase
    system_settings_uc: SystemSettingsUseCase
    daily_report_uc: DailyReportUseCase
    service_health_settings_uc: ServiceHealthSettingsUseCase
    update_service_uc: UpdateServiceUseCase

    async def update_service(self, caller: Caller, body: dict):
        return await self.action_runner.run(self.update_service_uc.update,
                                            call={"session": caller.session, "body": body}, unbox_call=True)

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
        return await self.action_runner.run(self.service_files_uc.download,
                                            call={"session": caller.session, "service": service, "name": name},
                                            unbox_call=True)

    async def list_service_links(self, caller: Caller, service: str):
        return await self.action_runner.run(self.service_links_uc.list_links,
                                            call={"session": caller.session, "service": service}, unbox_call=True)

    async def replace_service_links(self, caller: Caller, body: dict):
        return await self.action_runner.run(self.service_links_uc.replace,
                                            call={"session": caller.session, "body": body}, unbox_call=True)

    async def list_service_contacts(self, caller: Caller, service: str):
        return await self.action_runner.run(self.service_contacts_uc.list_contacts,
                                            call={"session": caller.session, "service": service}, unbox_call=True)

    async def replace_service_contacts(self, caller: Caller, body: dict):
        return await self.action_runner.run(self.service_contacts_uc.replace_contacts,
                                            call={"session": caller.session, "body": body}, unbox_call=True)

    async def list_service_workgroups(self, caller: Caller, service: str):
        return await self.action_runner.run(self.service_contacts_uc.list_workgroups,
                                            call={"session": caller.session, "service": service}, unbox_call=True)

    async def replace_service_workgroups(self, caller: Caller, body: dict):
        return await self.action_runner.run(self.service_contacts_uc.replace_workgroups,
                                            call={"session": caller.session, "body": body}, unbox_call=True)

    async def service_sync_state(self, caller: Caller, service: str):
        return await self.action_runner.run(self.service_info_sync_uc.sync_state,
                                            call={"session": caller.session, "service": service}, unbox_call=True)

    async def sync_service_info(self, caller: Caller, body: dict):
        return await self.action_runner.run(self.service_info_sync_uc.sync,
                                            call={"session": caller.session, "body": body}, unbox_call=True)

    async def apply_service_info(self, caller: Caller, body: dict):
        return await self.action_runner.run(self.service_info_sync_uc.apply,
                                            call={"session": caller.session, "body": body}, unbox_call=True)

    async def fill_empty_service_team(self, caller: Caller, body: dict):
        return await self.action_runner.run(self.service_info_sync_uc.fill_empty_team,
                                            call={"session": caller.session, "body": body}, unbox_call=True)

    async def get_user(self, caller: Caller, user_id: int):
        return await self.action_runner.run(self.get_user_uc.get,
                                            call={"session": caller.session, "user_id": user_id}, unbox_call=True)

    async def login_with_pin(self, username, pin: str):
        def exec(arg):
            return self.quick_access_uc.check_pin(username, pin)

        return await self.action_runner.run(exec)

    async def get_telegram_settings(self, caller: Caller):
        return await self.action_runner.run(self.system_settings_uc.get_telegram,
                                            call={"session": caller.session}, unbox_call=True)

    async def save_telegram_settings(self, caller: Caller, body: dict):
        return await self.action_runner.run(self.system_settings_uc.save_telegram,
                                            call={"session": caller.session, "body": body}, unbox_call=True)

    async def issue_pairing_code(self, caller: Caller):
        return await self.action_runner.run(self.system_settings_uc.issue_pairing_code,
                                            call={"session": caller.session}, unbox_call=True)

    async def unbind_telegram_group(self, caller: Caller):
        return await self.action_runner.run(self.system_settings_uc.unbind_telegram_group,
                                            call={"session": caller.session}, unbox_call=True)

    async def get_mail_settings(self, caller: Caller):
        return await self.action_runner.run(self.system_settings_uc.get_mail,
                                            call={"session": caller.session}, unbox_call=True)

    async def save_mail_settings(self, caller: Caller, body: dict):
        return await self.action_runner.run(self.system_settings_uc.save_mail,
                                            call={"session": caller.session, "body": body}, unbox_call=True)

    async def send_test_mail(self, caller: Caller, to: str):
        return await self.action_runner.run(self.system_settings_uc.send_test_mail,
                                            call={"session": caller.session, "to": to}, unbox_call=True)

    async def get_report_settings(self, caller: Caller):
        return await self.action_runner.run(self.daily_report_uc.get_settings,
                                            call={"session": caller.session}, unbox_call=True)

    async def save_report_settings(self, caller: Caller, body: dict):
        return await self.action_runner.run(self.daily_report_uc.save_settings,
                                            call={"session": caller.session, "body": body}, unbox_call=True)

    async def send_report_now(self, caller: Caller):
        return await self.action_runner.run(self.daily_report_uc.send_now,
                                            call={"session": caller.session}, unbox_call=True)

    async def apply_glitchtip(self, caller: Caller):
        return await self.action_runner.run(self.system_settings_uc.apply_glitchtip,
                                            call={"session": caller.session}, unbox_call=True)

    async def runtime_settings(self, caller: Caller):
        return await self.action_runner.run(self.system_settings_uc.runtime,
                                            call={"session": caller.session}, unbox_call=True)

    async def get_service_health_settings(self, caller: Caller):
        return await self.action_runner.run(self.service_health_settings_uc.get,
                                            call={"session": caller.session}, unbox_call=True)

    async def apply_service_health_settings(self, caller: Caller, body: dict):
        return await self.action_runner.run(self.service_health_settings_uc.apply,
                                            call={"session": caller.session, "body": body}, unbox_call=True)

    async def get_one_service_health_settings(self, caller: Caller, service: str):
        return await self.action_runner.run(self.service_health_settings_uc.get_service,
                                            call={"session": caller.session, "service": service}, unbox_call=True)

    async def apply_one_service_health_settings(self, caller: Caller, service: str, body: dict):
        return await self.action_runner.run(self.service_health_settings_uc.apply_service,
                                            call={"session": caller.session, "service": service, "body": body},
                                            unbox_call=True)

    async def set_service_healthcheck(self, caller: Caller, body: dict):
        body = body or {}
        return await self.action_runner.run(
            self.service_health_settings_uc.set_enabled,
            call={
                "session": caller.session,
                "service": body.get("service"),
                "enabled": body.get("enabled") is not False,
                "machine_ips": body.get("machine_ips"),
            },
            unbox_call=True,
        )

    async def save_link_node(self, caller: Caller, body: dict):
        return await self.action_runner.run(self.link_nodes_uc.save,
                                            call={"session": caller.session, "body": body}, unbox_call=True)

    async def clear_link_node(self, caller: Caller, place: str):
        return await self.action_runner.run(self.link_nodes_uc.clear,
                                            call={"session": caller.session, "place": place}, unbox_call=True)

    async def link_node_authors(self, caller: Caller):
        return await self.action_runner.run(self.link_nodes_uc.authors,
                                            call={"session": caller.session}, unbox_call=True)

    async def me(self, caller: Caller):
        return await self.action_runner.run(self.manage_users_uc.me,
                                            call={"session": caller.session}, unbox_call=True)

    async def update_my_timezone(self, caller: Caller, body: dict):
        return await self.action_runner.run(self.manage_users_uc.update_my_timezone,
                                            call={"session": caller.session, "body": body}, unbox_call=True)

    async def user_catalog(self, caller: Caller):
        return await self.action_runner.run(self.manage_users_uc.catalog,
                                            call={"session": caller.session}, unbox_call=True)

    async def list_users(self, caller: Caller):
        return await self.action_runner.run(self.manage_users_uc.list_users,
                                            call={"session": caller.session}, unbox_call=True)

    async def create_user(self, caller: Caller, body: dict):
        return await self.action_runner.run(self.manage_users_uc.create_user,
                                            call={"session": caller.session, "body": body}, unbox_call=True)

    async def update_user(self, caller: Caller, body: dict):
        return await self.action_runner.run(self.manage_users_uc.update_user,
                                            call={"session": caller.session, "body": body}, unbox_call=True)

    async def delete_user(self, caller: Caller, user_id: int):
        return await self.action_runner.run(self.manage_users_uc.delete_user,
                                            call={"session": caller.session, "user_id": user_id}, unbox_call=True)

    async def set_avatar(self, caller: Caller, user_id: int, data: bytes):
        return await self.action_runner.run(self.manage_users_uc.set_avatar,
                                            call={"session": caller.session, "user_id": user_id, "data": data},
                                            unbox_call=True)

    async def clear_avatar(self, caller: Caller, user_id: int):
        return await self.action_runner.run(self.manage_users_uc.clear_avatar,
                                            call={"session": caller.session, "user_id": user_id}, unbox_call=True)

    async def read_avatar(self, caller: Caller, user_id: int):
        return await self.action_runner.run(self.manage_users_uc.read_avatar,
                                            call={"session": caller.session, "user_id": user_id}, unbox_call=True)

    async def list_machines(self, caller: Caller):
        return await self.action_runner.run(self.manage_machines_uc.list_machines,
                                            call={"session": caller.session}, unbox_call=True)

    async def save_machine(self, caller: Caller, body: dict):
        return await self.action_runner.run(self.manage_machines_uc.save_machine,
                                            call={"session": caller.session, "body": body}, unbox_call=True)

    async def delete_machine(self, caller: Caller, ip: str):
        return await self.action_runner.run(self.manage_machines_uc.delete_machine,
                                            call={"session": caller.session, "ip": ip}, unbox_call=True)

    async def machine_overview(self, caller: Caller, ip: str = None):
        return await self.action_runner.run(self.machine_status_uc.overview,
                                            call={"session": caller.session, "ip": ip}, unbox_call=True)

    async def reboot_machine(self, caller: Caller, ip: str):
        return await self.action_runner.run(self.machine_status_uc.reboot,
                                            call={"session": caller.session, "ip": ip}, unbox_call=True)

    async def assign_machine_duty(self, caller: Caller, ip: str, user_id: int, role: str = None):
        return await self.action_runner.run(self.machine_duty_uc.assign,
                                            call={"session": caller.session, "ip": ip, "user_id": user_id,
                                                  "role": role},
                                            unbox_call=True)

    async def clear_machine_duty(self, caller: Caller, ip: str, user_id: int = None):
        return await self.action_runner.run(self.machine_duty_uc.clear,
                                            call={"session": caller.session, "ip": ip, "user_id": user_id},
                                            unbox_call=True)

    async def machine_duty_roster(self, caller: Caller):
        return await self.action_runner.run(self.machine_duty_uc.roster,
                                            call={"session": caller.session}, unbox_call=True)

    async def notify_machine_duty(self, caller: Caller, ip: str, subject: str, message: str, take=None):
        return await self.action_runner.run(self.machine_duty_uc.notify,
                                            call={"session": caller.session, "ip": ip, "subject": subject,
                                                  "message": message, "take": take},
                                            unbox_call=True)

    async def assign_service_duty(self, caller: Caller, service_id: int, user_id: int, role: str = None):
        return await self.action_runner.run(self.service_duty_uc.assign,
                                            call={"session": caller.session, "service_id": service_id,
                                                  "user_id": user_id, "role": role},
                                            unbox_call=True)

    async def clear_service_duty(self, caller: Caller, service_id: int, user_id: int = None):
        return await self.action_runner.run(self.service_duty_uc.clear,
                                            call={"session": caller.session, "service_id": service_id,
                                                  "user_id": user_id},
                                            unbox_call=True)

    async def service_duty_roster(self, caller: Caller):
        return await self.action_runner.run(self.service_duty_uc.roster,
                                            call={"session": caller.session}, unbox_call=True)

    async def notify_service_duty(self, caller: Caller, service: str, subject: str, message: str, machine_ips,
                                  card=None, take=None):
        return await self.action_runner.run(self.service_duty_uc.notify,
                                            call={"session": caller.session, "service": service, "subject": subject,
                                                  "message": message, "machine_ips": machine_ips, "card": card,
                                                  "take": take},
                                            unbox_call=True)

    async def telegram_verify(self, caller: Caller, telegram_username: str, chat_id: int):
        return await self.action_runner.run(
            self.manage_users_uc.telegram_verify,
            call={"session": caller.session, "telegram_username": telegram_username, "chat_id": chat_id},
            unbox_call=True,
        )

    async def telegram_reset_pin(self, caller: Caller, telegram_username: str):
        return await self.action_runner.run(
            self.manage_users_uc.telegram_reset_pin,
            call={"session": caller.session, "telegram_username": telegram_username},
            unbox_call=True,
        )

    async def telegram_daily_pins(self, caller: Caller):
        return await self.action_runner.run(
            self.manage_users_uc.telegram_daily_pins,
            call={"session": caller.session},
            unbox_call=True,
        )

    async def claim_telegram_group(self, caller: Caller, body: dict):
        return await self.action_runner.run(
            self.system_settings_uc.claim_telegram_group,
            call={
                "session": caller.session,
                "code": body.get("code"),
                "chat_id": body.get("chat_id"),
                "title": body.get("title"),
                "telegram_username": body.get("telegram_username"),
            },
            unbox_call=True,
        )

    async def sync_telegram_topic(self, caller: Caller, body: dict):
        return await self.action_runner.run(
            self.system_settings_uc.sync_telegram_topic,
            call={
                "session": caller.session,
                "chat_id": body.get("chat_id"),
                "thread_id": body.get("thread_id"),
                "title": body.get("title"),
            },
            unbox_call=True,
        )

    async def save_telegram_panel_message(self, caller: Caller, body: dict):
        return await self.action_runner.run(
            self.system_settings_uc.save_telegram_panel_message,
            call={
                "session": caller.session,
                "chat_id": body.get("chat_id"),
                "category": body.get("category"),
                "thread_id": body.get("thread_id"),
                "message_id": body.get("message_id"),
            },
            unbox_call=True,
        )

    async def save_telegram_keyed_message(self, caller: Caller, body: dict):
        return await self.action_runner.run(
            self.system_settings_uc.save_telegram_keyed_message,
            call={
                "session": caller.session,
                "chat_id": body.get("chat_id"),
                "key": body.get("key"),
                "thread_id": body.get("thread_id"),
                "message_id": body.get("message_id"),
            },
            unbox_call=True,
        )

    async def officer_snapshot(self, caller: Caller, telegram_username: str):
        return await self.action_runner.run(
            self.officer_bot_uc.snapshot,
            call={"session": caller.session, "telegram_username": telegram_username},
            unbox_call=True,
        )

    async def officer_leave(self, caller: Caller, telegram_username: str, kind: str, ref: str):
        return await self.action_runner.run(
            self.officer_bot_uc.leave,
            call={"session": caller.session, "telegram_username": telegram_username, "kind": kind, "ref": ref},
            unbox_call=True,
        )

    async def officer_unmute(self, caller: Caller, telegram_username: str, service: str, unit: str,
                             category: str, checker: str):
        return await self.action_runner.run(
            self.officer_bot_uc.unmute,
            call={
                "session": caller.session,
                "telegram_username": telegram_username,
                "service": service,
                "unit": unit,
                "category": category,
                "checker": checker,
            },
            unbox_call=True,
        )

    async def officer_take(self, caller: Caller, telegram_username: str, scope: dict):
        return await self.action_runner.run(
            self.officer_bot_uc.take,
            call={"session": caller.session, "telegram_username": telegram_username, "scope": scope},
            unbox_call=True,
        )

    async def telegram_actor(self, caller: Caller, telegram_username: str):
        return await self.action_runner.run(
            self.system_settings_uc.telegram_actor,
            call={"session": caller.session, "telegram_username": telegram_username},
            unbox_call=True,
        )

    async def validate_token(self, token: str):
        def exec(arg):
            return self.quick_access_uc.validate_token(token)

        return await self.action_runner.run(exec)
