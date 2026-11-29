"""
Контрольные «моменты» сервиса в Redis: событие должно повторяться не реже чем раз в N часов.

Просроченные моменты попадают в healthcheck (warning или fail, если critical=True).
"""
import datetime
import json
from dataclasses import dataclass

from ago import human
from src.mybootstrap_core_itskovichanton.logger import log
from src.mybootstrap_core_itskovichanton.redis_service import RedisService
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.apis.common.hc.backend.hc import HealthCheckUsecase, warn


@dataclass
class _Moment:
    """Одно зарегистрированное событие: когда было, насколько критично, допустимый простой."""

    critical: bool = False
    happened_at: datetime = datetime.datetime.now()
    extra: any = None
    next_moment_within_dur_hours: int = 24


@bean
class Moments:
    """Hash ``{app}:moments``. ``register`` создаёт «давнее» событие, чтобы сразу загорелся health, пока не вызовут happened."""

    rds: RedisService
    healthcheck_uc: HealthCheckUsecase

    def init(self, **kwargs):
        self._moments = self.rds.make_map(hname="moments", value_class=_Moment)
        self.healthcheck_uc.get_health().add_check(self._important_moments)

    def reset(self, name):
        """Убрать момент из Redis (проверка больше не участвует в health)."""
        self._moments.delete(name)

    @log("register", _action="notify-happened")
    def register(self, name, next_moment_within_dur_hours=24):
        """Завести слот, если его ещё нет: happened_at = «давно», чтобы health требовал первое реальное событие."""
        if not self._moments.get(name):
            return self.happened(
                name,
                next_moment_within_dur_hours=next_moment_within_dur_hours,
                when=datetime.datetime.now() - datetime.timedelta(days=1000),
            )

    @log("moments", _action="notify-happened")
    def happened(self, name, extra=None, next_moment_within_dur_hours=24, when=None, critical=False):
        """Зафиксировать, что событие произошло сейчас (или в ``when``)."""
        if not when:
            when = datetime.datetime.now()
        self._moments.set(
            name,
            _Moment(
                extra=extra,
                critical=critical,
                next_moment_within_dur_hours=next_moment_within_dur_hours,
                happened_at=when,
            ),
        )
        return self._moments.get(name)

    def _important_moments(self):
        """Колбэк healthcheck: свежие vs просроченные; critical просрочка роняет health в fail."""
        now = datetime.datetime.now()
        problems = []
        oks = []
        warning_mode = True
        for name, m in self._moments.get_all().items():
            max_dur = datetime.timedelta(hours=m.next_moment_within_dur_hours)
            last = now - m.happened_at
            if m.critical:
                warning_mode = False
            if last > max_dur:
                problems.append(
                    {f"Событие '{name}' произошло в {m.happened_at}, что {human(last)} > {max_dur}": m.extra}
                )
            else:
                oks.append({f"Событие '{name}' произошло {human(last)} < {max_dur}": m.extra})
        if oks or problems:
            r = json.dumps({"Свежие": oks or 0, "Просроченные": problems or 0}, default=str)
            if warning_mode and problems:
                r = warn(r)
        else:
            r = None
        return (not problems) or warning_mode, r
