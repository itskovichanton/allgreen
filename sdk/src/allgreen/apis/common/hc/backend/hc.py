"""Usecase healthcheck: проверки БД/Redis, обёртки retry и мониторинг сертификатов."""

import json
import os
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, Dict

from healthcheck import HealthCheck
from requests import Session
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.redis_service import RedisService
from src.mybootstrap_core_itskovichanton.shell import ShellService
from src.mybootstrap_core_itskovichanton.utils import get_method_name, to_dict_deep, check_url_availability_by_url
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_fastapi_itskovichanton.middleware_stats import StatsHolder
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException
from src.mybootstrap_pyauth_itskovichanton.backend.auth import Authentificator
from src.mybootstrap_pyauth_itskovichanton.entities import User


@dataclass
class _HCResult:
    result: any = None
    err: str = None


class HealthCheckUsecase(Protocol):
    """Контракт сборки и расширения набора проверок готовности сервиса."""

    def how_are_you(self) -> dict:
        """Запускает все checks и возвращает JSON-результат healthcheck."""
        ...

    def get_health(self) -> HealthCheck:
        """Экземпляр healthcheck для регистрации новых проверок."""
        ...

    def set_failed(self):
        """Принудительно помечает сервис как failed для тестов."""
        ...

    def get_check_url_available(self, url, session: Session = None, enable_socket_check=True, enable_telnet_check=True):
        """Фабрика check-функции доступности внешнего URL."""
        ...

    def with_retrying(self, _method, _name=None, _bad_after=10, _reset_bad_after_success=True):
        """Оборачивает метод: счётчик ошибок и отдельный check в health."""
        ...

    def cert_expiration(self, certs: list[str], name=None, cmd_dir=None, instruction=None):
        """Check предупреждения об истечении TLS-сертификатов через shell-скрипты."""
        ...

    def lissi_soft_expiration(self):
        """Check срока лицензии P12FromGostCSP (ЛИССИ-Софт)."""
        ...

    def moment_is_coming(self, name: str, when: datetime, msg: str):
        """Check приближения календарного события (предупреждение за 30 дней)."""
        ...

    def with_hc(self, _method, _name=None):
        """Сохраняет последний результат/ошибку вызова в Redis и exposes в health."""
        ...


@dataclass
class _ExCounter:
    ex: BaseException | None
    remains: int = 10


def cert_expiration_msg(cert, cert_info):
    issuer = cert_info["issuer"]
    subject = cert_info["subject"]
    serial = cert_info["serial"]
    expiration_date = cert_info["expiration_date"]
    expiration_after = expiration_date - datetime.now()
    return (f"Внимание! Сертификат {cert}, серийный номер {serial} на пользователя '{subject}' истекает "
            f"через {expiration_after}, дата истечения: {expiration_date}. Сертификат выдан '{issuer}'")


def failed_to_check_cert_msg(cert, ex):
    return f"Внимание! Не удалось проверить сертификат {cert}: {str(ex)}"


@dataclass
class _Warnings:
    lissisoft_expiration_date: str = '10.01.2026'


def warn(msg):
    return f"warning:{str(msg)}".strip()


@bean(warnings=("hc.warnings", _Warnings, _Warnings()))
class HealthCheckUsecaseImpl(HealthCheckUsecase):
    """Реализация: стандартные checks, статистика HTTP и служебный пользователь doctor."""

    redis_service: RedisService
    auth: Authentificator
    shell_service: ShellService
    logger_service: LoggerService
    http_middleware_stats: StatsHolder

    def init(self, **kwargs):
        """Регистрирует базовые checks и тестового пользователя drhousemd."""
        health = HealthCheck()
        self._health = health
        self._failed = False
        self._start = datetime.now()
        self._hc_results = self.redis_service.make_map(value_class=_HCResult, hname="hc")
        self._tryings: Dict[str, _ExCounter] = {}
        self._health = health
        health.add_check(self._check_failed)
        health.add_check(self._lifetime)
        health.add_check(self._outcoming_requests_stats)
        health.add_check(self._check_redis)
        health.add_check(self._server_stats)
        self.auth.register(
            User(username="drhousemd", role="doctor",
                 password="def8b02#979fc729af9ee281fed963f2defdf456277f2c24b6df3@777b1e91da", id=-21),
            idempotent=True,
        )

    def _server_stats(self):
        return True, json.dumps(self.http_middleware_stats.get(), ensure_ascii=True)

    def _lifetime(self):
        return True, str(datetime.now() - self._start)

    def _outcoming_requests_stats(self):
        a = {session_name: {'stats_by_url': {url: v.summary() for url, v in stats.stats.items()},
                            'main-url-availability': stats.availability} for
             session_name, stats in self.logger_service.get_session_stats().items()}
        return True, json.dumps(to_dict_deep(a), ensure_ascii=True, default=str)

    def set_failed(self):
        """Устанавливает флаг _failed для check _check_failed."""
        self._failed = True
        return "done"

    def get_check_url_available(self, url, session: Session = None, enable_socket_check=True, enable_telnet_check=True):
        def checker():
            r = check_url_availability_by_url(url, session=session, enable_socket_check=enable_socket_check,
                                              enable_telnet_check=enable_telnet_check)
            available = False if r.error else True
            msg = ("Доступно" if available else r.error) + f". Метод проверки: {r.method}"
            if not available:
                msg = warn(msg)
            return available, msg

        checker.__name__ = f"Доступность {url}"
        return checker

    def _check_failed(self):
        if self._failed:
            return False, "запланированный фейл"
        return True, "запланированного фейла нет"

    def _check_redis(self):
        try:
            available = True
            self.redis_service.check_availability(timeout=5)
        except:
            available = False
        return True, json.dumps({
            "address": "redis://" + self.redis_service.get_address(),
            "available": available,
        })

    def _db_stats(self):
        return True, json.dumps(self.db.get_stats(), ensure_ascii=True)

    def get_health(self) -> HealthCheck:
        """Возвращает накопленный объект HealthCheck."""
        return self._health

    def how_are_you(self) -> dict:
        """Парсит результат run() в dict для HTTP-ответа."""
        return json.loads(self._health.run()[0])

    def with_retrying(self, _method, _name=None, _bad_after=10, _reset_bad_after_success=True):
        """Декоратор с понижением remains и check «Сервис работает штатно»."""

        if not _name:
            _name = get_method_name(_method)

        def get_tryings(ex=None):
            return self._tryings.get(_name, _ExCounter(remains=_bad_after, ex=ex))

        def f(*args, **kwargs):
            try:
                r = _method(*args, **kwargs)
                if _reset_bad_after_success:
                    self._tryings.pop(_name, None)
                return r
            except BaseException as ex:
                self._tryings[_name] = get_tryings(ex)
                self._tryings[_name].remains -= 1
                raise ex

        def _hc():
            remains = get_tryings().remains
            passed = remains > 0
            return (passed, f"Сервис работает штатно. До плохого состояния осталось {remains} неудач"
            if passed else f"Слишком много неудач при работе сервиса")

        _hc.__name__ = _name
        self._health.add_check(_hc)

        return f

    def moment_is_coming(self, name: str, when: datetime, msg: str):
        """Регистрирует check с именем moment_is_coming_{name}."""
        _msg = msg

        def _hc():
            time_before_moment = when - datetime.now()
            good = time_before_moment.days > 30
            return good, warn("ok" if good else f"Время до события '{_msg}' = {time_before_moment}")

        _hc.__name__ = f"moment_is_coming_{name}"

        return _hc

    def lissi_soft_expiration(self):
        """Check лицензии ЛИССИ: warning если меньше 30 дней до даты."""
        time_before_expiration = self.warnings.lissisoft_expiration_date - datetime.now()
        good = time_before_expiration.days > 30
        msg = "ok" if good else f"Лицензия на программу P12FromGostCSP от ООО «ЛИССИ-Софт» истекает через {time_before_expiration}"
        return good, warn(msg)

    def cert_expiration(self, certs: list[str], name=None, cmd_dir=None, instruction=None):
        """Возвращает callable-check: shell get_cert_info_*.sh для каждого сертификата."""

        def _cert_expiration():

            expiring_soon = []
            failed_to_check = []

            for cert in certs:
                try:
                    cert_info = self.shell_service.execute("bash",
                                                           os.path.abspath(
                                                               os.path.join(cmd_dir, f"get_cert_info_{cert}.sh"),
                                                           ),
                                                           cwd=cmd_dir)

                    cert_info = json.loads(cert_info)

                    expiration_date = cert_info.pop('expiry_date', None) or cert_info.pop('exp_date', None)
                    if expiration_date:
                        expiration_date = datetime.strptime(expiration_date, '%b %d %H:%M:%S %Y %Z')
                    else:
                        expiration_date = cert_info.pop('expiration_date', None)
                        if expiration_date:
                            expiration_date = datetime.strptime(expiration_date, '%d/%m/%Y %H:%M:%S %Z')
                    if expiration_date:
                        cert_info['expiration_date'] = expiration_date
                    else:
                        raise CoreException(message='Не удалось получить дату истечения сертификата')

                    expiration_after = expiration_date - datetime.now()
                    if expiration_after.days <= 20:
                        expiring_soon.append((cert, cert_info))
                except BaseException as ex:
                    failed_to_check.append((cert, ex))

            expiring_msg = "\n\n".join([cert_expiration_msg(*x) for x in expiring_soon])
            failed_to_check_msg = "\n\n".join([failed_to_check_cert_msg(*x) for x in failed_to_check])
            msg = f"{expiring_msg}\n\n{failed_to_check_msg}"
            msg = msg.strip()
            is_failed = len(msg) == 0
            if msg and instruction:
                msg += f"\nИнструкция по обновлению:\n{instruction}"
            return is_failed, f'warning:{msg.strip() or "ok"}'

        if name:
            _cert_expiration.__name__ = name

        return _cert_expiration

    def with_hc(self, _method, _name=None):
        """Декоратор с сохранением последнего успеха/ошибки в Redis hc map."""
        if not _name:
            _name = get_method_name(_method)

        def f(*args, **kwargs):
            try:
                r = _method(*args, **kwargs)
                self._hc_results.set(_name, _HCResult(result=r or "Успех"))
                return r
            except Exception as e:
                self._hc_results.set(_name, _HCResult(err=str(e)))
                raise

        def _hc():
            r = self._hc_results.get(_name)
            if r and r.err:
                return False, warn(r.err)
            return True, r.result or "Еще не вызывалось"

        _hc.__name__ = _name
        self._health.add_check(_hc)

        return f
