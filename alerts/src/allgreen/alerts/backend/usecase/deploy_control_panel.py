import asyncio
import datetime
import json
from asyncio import sleep
from dataclasses import dataclass, field

from fastcore.parallel import threaded
from src.mybootstrap_core_itskovichanton.utils import to_dict_deep
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

from src.allgreen.alerts.backend.apis.paas import PaaS
from src.allgreen.alerts.backend.usecase.format_utils import format_dict
from src.allgreen.alerts.backend.usecase.telegrambot import TelegramBotClient
from src.allgreen.alerts.entities.common import Deploy, Machine

sep = '\n'


def _get_machine_msg(machine: Machine):
    return f"""
🖥Машина {machine.ip}

имя = {machine.name}
описание = {machine.description}
окруж = {machine.env}
доступность = {machine.info.available}
использ.диска = {int(100 * machine.info.disk.used_perc()) if machine.info.disk else "none"}%
использ.озу = {int(100 * machine.info.ram.used_perc()) if machine.info.ram else "none"}%
использ.цп = {int(100 * machine.info.cpu.used_perc()) if machine.info.cpu else "none"}%
самый тяжелый для цп процесс = {machine.info.cpu.stressing_process if machine.info.cpu else "none"},
тест соединения = {str(machine.info.connection_error) if machine.info.connection_error else "OK"},

ⓘ Инфо:
{sep.join(format_dict(to_dict_deep(machine.info))) if machine.info else "-"}
"""


_paas_services = ['alerts', 'paas', 'paasadmin']

_checkers = {
    "_db_stats": "⛁ Обращения к БД",
    "_check_db": "⛁ Работает ли БД",
    "_server_stats": "🌍Ответы HTTP-сервера",
    "_check_redis": "🛢️ Redis",
    "_outcoming_requests_stats": "📶 Исходящие HTTP-запросы",
    "_lifetime": "🩵 Время жизни"
}


@dataclass
class _Config:
    update_interval_min = 10
    countries: list[str] = field(default_factory=lambda: ["kg", "ru", "az"])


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

    def init(self, **kwargs):
        self._current_actions = {}
        self.tg.add_callback(self._on_button_callback)
        self.tg.add_command_handler("start", self.start)
        self._start_auto_updates()

    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await self._update()

    async def _on_button_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE, value: dict):
        action = value["action"]
        args = value["args"]
        match action:
            case "refresh_menu":
                await self._update_for_country(args["country"])
            case "set_action":
                self._set_current_action(args, update.effective_user.username,
                                         update.effective_message.message_thread_id)
            case "exec_action":
                await self._exec_current_action(args, update.effective_user.username,
                                                update.effective_message.message_thread_id)

    @threaded
    def _start_auto_updates(self):
        _event_loop = asyncio.new_event_loop()
        # asyncio.set_event_loop(_event_loop)
        _event_loop.run_until_complete(self._update())

    async def _update_for_country(self, country):

        try:
            print(f"_update_for_country for {country}")
            deploys = self.paas.find_deploys(Deploy(env="prod", machine=Machine(country=country)),
                                             with_machines=True).deploys
            deploys = [d for d in deploys if d.env == "prod" and (d.name not in _paas_services)]
            print(f"_update_for_country for {country} = {len(deploys)}")

            if deploys:
                await self.tg.send_msg(
                    thread=country,
                    text=f"Управление сервисами в {country.upper()} (актуально от {datetime.datetime.now()})",
                    reply_markup=self._create_deploys_keyboard(deploys, country),
                    key=f"control-panel:{country}",
                    ttl_sec=30e6
                )

        except BaseException as ex:
            await self.tg.send_error(ex, country)

    async def _update(self):
        while True:
            for country in self.cfg.countries:
                await self._update_for_country(country)
            await sleep(self.cfg.update_interval_min * 60)

    def _create_set_action_button(self, caption, action, **kwargs):
        return self._create_exec_action_button(caption, "set_action", set_action=action, args=kwargs)

    def _create_exec_action_button(self, caption, action, **kwargs):
        return InlineKeyboardButton(caption,
                                    callback_data=self.tg.register_callback_data(action=action, args=kwargs))

    def _create_deploys_keyboard(self, deploys: list[Deploy], country):
        keyboard = []

        # Основные кнопки
        for d in deploys:
            caption = (d.service["title"] +
                       ("" if d.active == "running" and d.port_status == "LISTEN" else " 🆘")) if d.service else d.name

            keyboard.append([InlineKeyboardButton(
                text=caption,
                callback_data=self.tg.register_callback_data(
                    action="exec_action", obj="deploy", args={"systemd_name": d.systemd_name, "machine": d.machine},
                )
            )])

        keyboard.append([
            self._create_set_action_button("⏹️ Стоп", "stop"),
            self._create_set_action_button("♻️ Рестарт", "restart"),
            self._create_exec_action_button("🔄 Обновить", "refresh_menu", country=country),
        ])
        keyboard.append([
            self._create_set_action_button("🌿 Здоровье", "health_all"),
            self._create_set_action_button("ⓘ Инфо", "info")
        ])

        return InlineKeyboardMarkup(keyboard)

    def _set_current_action(self, action, actor_username, thread_id):
        self._current_actions[(actor_username, thread_id)] = action["set_action"]

    async def _exec_current_action(self, args, actor_username, thread_id):
        action = self._current_actions.get((actor_username, thread_id)) or "info"
        if action.startswith("health"):
            return await self._exec_action_health(action, thread_id, **args)
        if action.startswith("info"):
            return await self._exec_action_common_info(thread_id, **args)
        return await self._execute_deploy_action(actor_username, thread_id, action, args)

    async def _exec_action_common_info(self, thread_id, machine, systemd_name):
        d, machine = await self._find_deploy(systemd_name, machine, thread_id)
        await self._send_deploy_service_info(d, machine, thread_id)
        await self._send_deploy_runner_info(d, machine, thread_id)

    async def _exec_action_health(self, action, thread_id, machine, systemd_name):
        d, machine = await self._find_deploy(systemd_name, machine, thread_id, with_syslog_problems=True)
        await self._send_deploy_health(d, thread_id, _calc_checkers(action))
        await self._send_machine_health(thread_id, machine)
        await self._send_deploy_problems_by_syslog(thread_id, machine, d)

    async def _find_deploy(self, systemd_name, machine, thread_id, with_syslog_problems=False):
        d = self.paas.find_deploys(filter=Deploy(systemd_name=systemd_name, machine=Machine(ip=machine)),
                                   with_machines=True, with_healthcheck=True, with_syslog_problems=with_syslog_problems)
        if d:
            return d.deploys[0], d.machines[machine]

        await self.tg.send_msg(f"Не удалось получить информацию о сервисе {systemd_name}", thread_id,
                               is_error=True, key=f"_find_deploy-failed:{systemd_name}")

    async def _send_deploy_service_info(self, d: Deploy, m: Machine, thread_id):
        s = d.service
        if not s:
            return

        category = s['country']['name'] if (s and s['country']) else "❔"
        msg = f"""
ℹ️Информация о сервисе {s['title'] or s['name']}

📁Категория: {category}
⏱️Создан: {s['created_at']}

🦊Репозиторий: {s['gitlab_url']}

ℹ️Описание:
{s['description']}
"""
        await self.tg.send_msg(msg, thread=thread_id, ttl_sec=30,
                               key=f"_send_deploy_service_info:{d.systemd_name}:{m.ip}")

    async def _send_deploy_runner_info(self, d: Deploy, m: Machine, thread_id):
        msg = f"""
ℹ️Информация о запуске сервисе {d.name}

⚙️systemd-unit:
    Имя: {d.systemd_name}
    Состояние: {d.active}, {d.status}
    Состояние порта сервиса {d.port}: {d.port_status} {'🚨' if d.port_status != "LISTEN" else '✅'}
    
🖥Машина: 
    IP: {m.ip} 
    Описание: ({m.name}, {m.description})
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
{_checkers.get(checker) or ('🩺 Проверка ' + checker)} (🩺{d.name}) {"✅" if passed == 'True' else "🚨"}

{sep.join(format_dict(v))}
"""
            await self.tg.send_msg(msg, thread=thread_id,
                                   key=f"_send_deploy_health:{d.systemd_name}:{checker}",
                                   ttl_sec=30)

    async def _execute_deploy_action(self, actor_username, thread_id, action, args):
        await self.tg.send_msg(f"{actor_username} запустил действие {action.upper()} для {args}",
                               thread=thread_id, key=f"_execute_deploy_action:{actor_username}:{action}:{args}",
                               ttl_sec=10)
        return self.paas.execute_deploy_action(action=action, machine=args["machine"], deploy_name=args["systemd_name"])

    async def _send_machine_health(self, thread_id, m: Machine):

        if not m:
            return

        await self.tg.send_msg(_get_machine_msg(m), thread=thread_id,
                               key=f"_send_machine_health:{m.ip}:{m.country}",
                               ttl_sec=30)

    async def _send_deploy_problems_by_syslog(self, thread_id, m: Machine, d: Deploy):

        msg = f"""
🧾Анализ syslog {d.systemd_name}

{sep.join(format_dict(to_dict_deep(d.problems_by_syslog)))}
"""

        await self.tg.send_msg(msg, thread=thread_id,
                               key=f"_send_deploy_problems_by_syslog:{m.ip}:{m.country}",
                               ttl_sec=30)
