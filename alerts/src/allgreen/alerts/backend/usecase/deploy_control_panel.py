import asyncio
import datetime
import json
import threading
from asyncio import sleep
from dataclasses import dataclass

from fastcore.parallel import threaded
from src.mybootstrap_core_itskovichanton.utils import to_dict_deep
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, filters

from src.allgreen.alerts.backend.apis.adminapi import AdminApi
from src.allgreen.alerts.backend.apis.paas import PaaS
from src.allgreen.alerts.backend.usecase.format_utils import format_dict
from src.allgreen.alerts.backend.usecase.telegrambot import TelegramBotClient
from src.allgreen.alerts.entities.common import DEPLOY_MUTATE_PERMISSIONS, Deploy, Machine

sep = '\n'
_MUTATING_ACTIONS = frozenset({"stop", "restart", "start"})


def _get_machine_msg(machine: Machine):
    return f"""
🖥 Machine {machine.ip}

name = {machine.name}
description = {machine.description}
env = {machine.env}
available = {machine.info.available}
disk usage = {int(100 * machine.info.disk.used_perc()) if machine.info.disk else "none"}%
RAM usage = {int(100 * machine.info.ram.used_perc()) if machine.info.ram else "none"}%
CPU usage = {int(100 * machine.info.cpu.used_perc()) if machine.info.cpu else "none"}%
heaviest CPU process = {machine.info.cpu.stressing_process if machine.info.cpu else "none"},
connection test = {str(machine.info.connection_error) if machine.info.connection_error else "OK"},

ⓘ Info:
{sep.join(format_dict(to_dict_deep(machine.info))) if machine.info else "-"}
"""


_paas_services = ['alerts', 'paas', 'paasadmin']

_checkers = {
    "_db_stats": "⛁ DB access",
    "_check_db": "⛁ DB health",
    "_server_stats": "🌍 HTTP server responses",
    "_check_redis": "🛢️ Redis",
    "_outcoming_requests_stats": "📶 Outgoing HTTP requests",
    "_lifetime": "🩵 Uptime"
}


@dataclass
class _Config:
    update_interval_min = 10


def _calc_checkers(action):
    match action:
        case "health_redis":
            return ["_check_redis"]
        case "health_db":
            return ["_db_stats", "_check_db"]
        case "health_outcoming_requests_stats":
            return ["_outcoming_requests_stats"]
        case "health_server_stats":
            return ["_server_stats"]
    return []


@bean(cfg=("control-panel.deploys", _Config, _Config()))
class DeployControlPanel:
    tg: TelegramBotClient
    paas: PaaS
    admin: AdminApi

    def init(self, **kwargs):
        self._current_actions = {}
        self._locks_guard = threading.Lock()
        self._category_locks: dict[str, threading.Lock] = {}
        self._pinned_ids: dict[str, int] = {}
        self.tg.add_callback(self._on_button_callback)
        self.tg.add_command_handler("start", self.start, filters.ChatType.GROUPS)
        self._start_auto_updates()

    def _lock_for(self, category: str) -> threading.Lock:
        with self._locks_guard:
            lock = self._category_locks.get(category)
            if lock is None:
                lock = threading.Lock()
                self._category_locks[category] = lock
            return lock

    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.tg.has_work_group():
            return
        for category in self.tg.work_threads():
            await self._update_for_category(category)

    async def refresh_category(self, category: str):
        await self._update_for_category(category)

    async def _on_button_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE, value: dict):
        action = value["action"]
        args = value["args"]
        username = (update.effective_user.username or "").strip() if update.effective_user else ""
        thread_id = update.effective_message.message_thread_id if update.effective_message else None
        category = args.get("category") or self.tg.category_of(thread_id)
        who = self._actor(username)
        if not self._allowed(who, thread_id, category):
            await self.tg.send_msg(
                "Only a verified user can use this panel, and only in the topic of that category.",
                thread=thread_id, ttl_sec=15, key=f"panel-denied:{username}:{thread_id}",
            )
            return
        match action:
            case "refresh_menu":
                await self._update_for_category(category)
            case "set_action":
                if args.get("set_action") in _MUTATING_ACTIONS and not self._can_operate(who):
                    await self.tg.send_msg(
                    "No permission for Stop/Restart/Start (need service_actions or operate_deploys).",
                    thread=thread_id, ttl_sec=15,
                    key=f"panel-noperm:{username}:{thread_id}",
                    )
                    return
                self._set_current_action(args, username, thread_id)
            case "exec_action":
                await self._exec_current_action(args, username, thread_id, who)

    @threaded
    def _start_auto_updates(self):
        _event_loop = asyncio.new_event_loop()
        # asyncio.set_event_loop(_event_loop)
        _event_loop.run_until_complete(self._update())

    async def _update_for_category(self, category):
        # Serialize per category across both event loops (_update thread and Telegram polling)
        # so concurrent refreshes never post a second panel message in the same topic.
        lock = self._lock_for(category)
        await asyncio.to_thread(lock.acquire)
        try:
            thread_id = self.tg.work_threads().get(category)
            chat_id = self.tg.work_chat_id()
            if not thread_id or not chat_id:
                return
            print(f"_update_for_category for {category}")
            # with_machines=False: the keyboard only needs deploy rows; probing every
            # machine here makes the first panel post hang for a long time.
            deploys = self.paas.find_deploys(Deploy(env="prod", machine=Machine(category=category)),
                                             with_machines=False).deploys
            deploys = [d for d in deploys if d.env == "prod" and (d.name not in _paas_services)]
            print(f"_update_for_category for {category} = {len(deploys)}")
            key = f"control-panel:{category}"
            persisted_id = self.tg.panel_message_id(category)
            stored = self.tg.stored_message(key)
            if stored is None and persisted_id:
                self.tg.seed_message(key, persisted_id, thread_id, chat_id=chat_id)
                stored = self.tg.stored_message(key)
            stored_thread = stored[1] if stored else None
            if stored and (not stored_thread or int(stored_thread) != int(thread_id)):
                await self.tg.unpin_message(stored[0])
                await self.tg.delete_msg(stored[0], thread=stored_thread, key=key)
            sent = await self.tg.send_msg(
                thread=thread_id,
                text=f"Service control in {category} (as of {datetime.datetime.now()})",
                reply_markup=self._create_deploys_keyboard(deploys, category),
                key=key,
                ttl_sec=30e6,
                dedupe=False,
            )
            msg_id = getattr(sent, "message_id", None) if sent is not None else None
            if msg_id:
                if persisted_id != msg_id:
                    self.tg.remember_panel_message(category, msg_id)
                    self.admin.save_panel_message(chat_id, category, thread_id, msg_id)
                if self._pinned_ids.get(category) != msg_id:
                    if await self.tg.pin_message(msg_id):
                        self._pinned_ids[category] = msg_id

        except BaseException as ex:
            await self.tg.send_error(ex, category)
        finally:
            lock.release()

    def _actor(self, username: str) -> dict:
        if not username:
            return {}
        try:
            who = self.admin.actor(username)
        except BaseException:
            return {}
        return who if isinstance(who, dict) else {}

    def _allowed(self, who: dict, thread_id, category: str) -> bool:
        if not who or not category or self.tg.category_of(thread_id) != category:
            return False
        return bool(who.get("verified"))

    @staticmethod
    def _can_operate(who: dict) -> bool:
        perms = set(who.get("permissions") or [])
        return bool(perms & DEPLOY_MUTATE_PERMISSIONS)

    async def _update(self):
        while True:
            if self.tg.has_work_group() and self.tg.work_threads():
                for category in list(self.tg.work_threads()):
                    await self._update_for_category(category)
                await sleep(self.cfg.update_interval_min * 60)
            else:
                # Group binding arrives via IntegrationSync (~30s); keep trying.
                await sleep(15)

    def _create_set_action_button(self, caption, action, **kwargs):
        return self._create_exec_action_button(caption, "set_action", set_action=action, args=kwargs)

    def _create_exec_action_button(self, caption, action, **kwargs):
        return InlineKeyboardButton(caption,
                                    callback_data=self.tg.register_callback_data(action=action, args=kwargs))

    def _create_deploys_keyboard(self, deploys: list[Deploy], category):
        keyboard = []

        # Main buttons
        for d in deploys:
            caption = (d.service["title"] +
                       ("" if d.active == "running" and d.port_status == "LISTEN" else " 🆘")) if d.service else d.name
            machine = d.machine
            if hasattr(machine, "ip"):
                machine = machine.ip
            elif isinstance(machine, dict):
                machine = machine.get("ip")

            keyboard.append([InlineKeyboardButton(
                text=caption,
                callback_data=self.tg.register_callback_data(
                    action="exec_action", obj="deploy",
                    args={"systemd_name": d.systemd_name, "machine": machine, "category": category},
                )
            )])

        keyboard.append([
            self._create_set_action_button("⏹️ Stop", "stop"),
            self._create_set_action_button("♻️ Restart", "restart"),
            self._create_set_action_button("▶️ Start", "start"),
            self._create_exec_action_button("🔄 Refresh", "refresh_menu", category=category),
        ])
        keyboard.append([
            self._create_set_action_button("🌿 Health", "health_all"),
            self._create_set_action_button("ⓘ Info", "info")
        ])

        return InlineKeyboardMarkup(keyboard)

    def _set_current_action(self, action, actor_username, thread_id):
        self._current_actions[(actor_username, thread_id)] = action["set_action"]

    async def _exec_current_action(self, args, actor_username, thread_id, who: dict):
        args = dict(args)
        args.pop("category", None)
        action = self._current_actions.get((actor_username, thread_id)) or "info"
        if action.startswith("health"):
            return await self._exec_action_health(action, thread_id, **args)
        if action.startswith("info"):
            return await self._exec_action_common_info(thread_id, **args)
        if action in _MUTATING_ACTIONS and not self._can_operate(who):
            await self.tg.send_msg(
                "No permission for Stop/Restart/Start (need service_actions or operate_deploys).",
                thread=thread_id, ttl_sec=15,
                key=f"panel-noperm-exec:{actor_username}:{thread_id}",
            )
            return
        return await self._execute_deploy_action(actor_username, thread_id, action, args)

    async def _exec_action_common_info(self, thread_id, machine, systemd_name):
        found = await self._find_deploy(systemd_name, machine, thread_id)
        if not found:
            return
        d, machine = found
        await self._send_deploy_service_info(d, machine, thread_id)
        await self._send_deploy_runner_info(d, machine, thread_id)

    async def _exec_action_health(self, action, thread_id, machine, systemd_name):
        found = await self._find_deploy(systemd_name, machine, thread_id, with_syslog_problems=True)
        if not found:
            return
        d, machine = found
        await self._send_deploy_health(d, thread_id, _calc_checkers(action))
        await self._send_machine_health(thread_id, machine)
        await self._send_deploy_problems_by_syslog(thread_id, machine, d)

    async def _find_deploy(self, systemd_name, machine, thread_id, with_syslog_problems=False):
        try:
            d = self.paas.find_deploys(filter=Deploy(systemd_name=systemd_name, machine=Machine(ip=machine)),
                                       with_machines=True, with_healthcheck=True,
                                       with_syslog_problems=with_syslog_problems)
        except BaseException as ex:
            await self.tg.send_error(ex, thread=thread_id)
            return None
        deploy = d.deploys[0] if d and d.deploys else None
        machines = (d.machines or {}) if d else {}
        machine_obj = machines.get(machine)
        if machine_obj is None and deploy is not None:
            machine_obj = deploy.machine
        if deploy is not None and machine_obj is not None:
            return deploy, machine_obj

        await self.tg.send_msg(f"Could not get service info for {systemd_name}", thread=thread_id,
                               is_error=True, key=f"_find_deploy-failed:{systemd_name}")
        return None

    async def _send_deploy_service_info(self, d: Deploy, m: Machine, thread_id):
        s = d.service
        if not s:
            return

        category = s['category']['name'] if (s and s['category']) else "❔"
        msg = f"""
ℹ️ Service info: {s['title'] or s['name']}

📁 Category: {category}
⏱️ Created: {s['created_at']}

🦊 Repository: {s['repo_url']}

ℹ️ Description:
{s['description']}
"""
        await self.tg.send_msg(msg, thread=thread_id, ttl_sec=30,
                               key=f"_send_deploy_service_info:{d.systemd_name}:{m.ip}")

    async def _send_deploy_runner_info(self, d: Deploy, m: Machine, thread_id):
        msg = f"""
ℹ️ Runtime info for service {d.name}

⚙️ systemd unit:
    Name: {d.systemd_name}
    State: {d.active}, {d.status}
    Service port {d.port} state: {d.port_status} {'🚨' if d.port_status != "LISTEN" else '✅'}
    
🖥 Machine: 
    IP: {m.ip} 
    Description: ({m.name}, {m.description})
"""
        await self.tg.send_msg(msg, thread=thread_id,
                               key=f"_send_deploy_runner_info:{d.systemd_name}:{m.ip}",
                               ttl_sec=30)

    async def _send_deploy_health(self, d: Deploy, thread_id, checkers: list[str]):

        if not (d.healthcheck_result.result and "results" in d.healthcheck_result.result):
            return

        d.healthcheck_result.result["results"] = {x["checker"]: x for x in d.healthcheck_result.result["results"]}
        for h, v in d.healthcheck_result.result["results"].items():

            checker = v["checker"]
            if "_check_failed" == checker or (checkers and (checker not in checkers)):
                continue

            passed = str(v["passed"])
            try:
                del v["checker"]
                del v["timestamp"]
                del v["expires"]
                del v["passed"]
                v["output"] = json.loads(v["output"])
            except:
                ...
            msg = f"""
{_checkers.get(checker) or ('🩺 Check ' + checker)} (🩺{d.name}) {"✅" if passed == 'True' else "🚨"}

{sep.join(format_dict(v))}
"""
            await self.tg.send_msg(msg, thread=thread_id,
                                   key=f"_send_deploy_health:{d.systemd_name}:{checker}",
                                   ttl_sec=30)

    async def _execute_deploy_action(self, actor_username, thread_id, action, args):
        await self.tg.send_msg(f"{actor_username} started action {action.upper()} for {args}",
                               thread=thread_id, key=f"_execute_deploy_action:{actor_username}:{action}:{args}",
                               ttl_sec=10)
        return self.paas.execute_deploy_action(action=action, machine=args["machine"], deploy_name=args["systemd_name"],
                                               actor=actor_username or "telegram",
                                               reason=f"Manual {action} from Telegram")

    async def _send_machine_health(self, thread_id, m: Machine):

        if not m:
            return

        await self.tg.send_msg(_get_machine_msg(m), thread=thread_id,
                               key=f"_send_machine_health:{m.ip}:{m.category}",
                               ttl_sec=30)

    async def _send_deploy_problems_by_syslog(self, thread_id, m: Machine, d: Deploy):

        msg = f"""
🧾 Syslog analysis for {d.systemd_name}

{sep.join(format_dict(to_dict_deep(d.problems_by_syslog)))}
"""

        await self.tg.send_msg(msg, thread=thread_id,
                               key=f"_send_deploy_problems_by_syslog:{m.ip}:{m.category}",
                               ttl_sec=30)
