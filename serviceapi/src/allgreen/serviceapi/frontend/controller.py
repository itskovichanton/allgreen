import dacite
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.pipeline import ActionRunner
from src.mybootstrap_pyauth_itskovichanton.entities import Caller

from src.allgreen.serviceapi.backend.entity.common import Deploy
from src.allgreen.serviceapi.backend.usecase.checklistapp import CheckListAppBackendUseCase
from src.allgreen.serviceapi.backend.usecase.checklist_window import ChecklistWindowUseCase
from src.allgreen.serviceapi.backend.usecase.deploy_actions import DeployControllerUseCase
from src.allgreen.serviceapi.backend.usecase.get_deploy_url import GetDeployUrlUseCase
from src.allgreen.serviceapi.backend.usecase.health_snapshot_uc import HealthSnapshotUseCase
from src.allgreen.serviceapi.backend.usecase.health_window import HealthWindowUseCase
from src.allgreen.serviceapi.backend.usecase.healthcheck import HealthcheckUseCase
from src.allgreen.serviceapi.backend.usecase.healthcheck_settings import HealthcheckSettings, ServiceHealthcheckSwitch
from src.allgreen.serviceapi.backend.usecase.list_deploys import ListDeploysUseCase, DeployListing
from src.allgreen.serviceapi.backend.usecase.list_machines import ListMachinesUseCase
from src.allgreen.serviceapi.backend.usecase.sentry import SentryProcessorUseCase
from src.allgreen.serviceapi.backend.usecase.service_links import ServiceLinksUseCase
from src.allgreen.serviceapi.backend.usecase.service_materials import ServiceInfoSync


@bean
class Controller:
    action_runner: ActionRunner
    get_deploy_uc: GetDeployUrlUseCase
    restart_deploy_uc: DeployControllerUseCase
    list_deploys_uc: ListDeploysUseCase
    list_machines_uc: ListMachinesUseCase
    sentry: SentryProcessorUseCase
    checklist_app_uc: CheckListAppBackendUseCase
    checklist_window_uc: ChecklistWindowUseCase
    health_window_uc: HealthWindowUseCase
    health_snapshot_uc: HealthSnapshotUseCase
    service_links_uc: ServiceLinksUseCase
    service_info_sync: ServiceInfoSync
    healthcheck_settings: HealthcheckSettings
    healthcheck: HealthcheckUseCase
    service_healthcheck_switch: ServiceHealthcheckSwitch

    async def execute_action_on_deploy(self, deploy_name: str, action: str, machine: str, actor: str = None,
                                       reason: str = None):
        def execute_action(arg):
            return self.restart_deploy_uc.execute(deploy_name, action, machine, actor=actor, reason=reason)

        return await self.action_runner.run(execute_action, call=None)

    async def list_deploys(self, **kwargs):
        def preprocess(r: DeployListing):
            for deploy in r.deploys:
                deploy.machine = deploy.machine.ip
            return r

        def find(kwargs):
            kwargs["filter"] = dacite.from_dict(data=kwargs["filter"], data_class=Deploy)
            return self.list_deploys_uc.find(**kwargs)

        return await self.action_runner.run(find, preprocess, call=kwargs)

    async def get_internal_url(self, url: str):
        return await self.action_runner.run(self.get_deploy_uc.compile_url, call=url)

    async def process_sentry_webhook(self, data):
        return await self.action_runner.run(self.sentry.process_webhook, call=data)

    async def get_checklistapp_items(self, caller: Caller, auth: str, errors_only: bool = False):
        return await self.action_runner.run(
            self.checklist_app_uc.get_list,
            call={"auth": auth, "errors_only": errors_only},
        )

    async def checklist_history(self, caller: Caller, auth: str, day: str):
        return await self.action_runner.run(
            self.checklist_app_uc.history,
            call={"auth": auth, "day": day},
        )

    async def service_history(self, caller: Caller, auth: str, service: str, category: str, day: str, tz: str,
                              kind: str):
        return await self.action_runner.run(
            self.checklist_app_uc.service_history,
            call={"auth": auth, "service": service, "category": category, "day": day, "tz": tz, "kind": kind},
        )

    async def service_history_snapshot(self, caller: Caller, auth: str, service: str, category: str, day: str,
                                       tz: str, kind: str, format: str):
        return await self.action_runner.run(
            self.health_snapshot_uc.snapshot,
            call={"auth": auth, "service": service, "category": category, "day": day, "tz": tz, "kind": kind,
                  "format": format},
        )

    async def checklist_window(self, started_at: str, authorization: str | None):
        return await self.action_runner.run(
            self.checklist_window_uc.window,
            call={"started_at": started_at, "authorization": authorization},
            unbox_call=True,
        )

    async def health_window(self, started_at: str, authorization: str | None):
        return await self.action_runner.run(
            self.health_window_uc.window,
            call={"started_at": started_at, "authorization": authorization},
            unbox_call=True,
        )

    async def trigger_service_info_sync(self, body: dict, authorization: str | None):
        body = body or {}
        return await self.action_runner.run(
            self.service_info_sync.trigger,
            call={"service": body.get("service"), "mode": body.get("mode"), "authorization": authorization},
            unbox_call=True,
        )

    async def auth_with_pin(self, caller: Caller, **kwargs):
        return await self.action_runner.run(self.checklist_app_uc.login, call=kwargs)

    async def service_links(self):
        return await self.action_runner.run(self.service_links_uc.build, call=None)

    async def machine_status(self, ip: str = None):
        return await self.action_runner.run(self.list_machines_uc.snapshot, call=ip)

    async def reboot_machine(self, ip: str):
        return await self.action_runner.run(self.list_machines_uc.reboot, call=ip)

    async def health_settings(self):
        return await self.action_runner.run(self.healthcheck_settings.view, call=None)

    async def apply_health_settings(self, body: dict):
        return await self.action_runner.run(self.healthcheck_settings.apply, call=body)

    async def service_health_settings(self, service: str):
        return await self.action_runner.run(self.healthcheck_settings.view_service, call=service)

    async def apply_service_health_settings(self, service: str, body: dict):
        return await self.action_runner.run(
            lambda payload: self.healthcheck_settings.apply_service(service, payload),
            call=body,
        )

    async def run_healthchecks(self, auth: str):
        def run(_arg):
            self.checklist_app_uc._validate_auth(auth)
            return self.healthcheck.run_now()

        return await self.action_runner.run(run)

    async def run_service_healthcheck(self, service: str, auth: str):
        def run(_arg):
            self.checklist_app_uc._validate_auth(auth)
            return self.healthcheck.run_service(service)

        return await self.action_runner.run(run)

    async def service_machines(self, service: str):
        return await self.action_runner.run(
            lambda _arg: self.checklist_app_uc.machines_for_service(service or ""),
        )

    async def set_service_healthcheck(self, body: dict):
        body = body or {}
        return await self.action_runner.run(
            lambda payload: self.service_healthcheck_switch.set_enabled(
                payload.get("service"), payload.get("enabled") is not False,
            ),
            call=body,
        )
