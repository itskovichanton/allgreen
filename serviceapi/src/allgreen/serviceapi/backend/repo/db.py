import time
from dataclasses import dataclass
from typing import Protocol

from peewee import PostgresqlDatabase
from src.allgreen.db.peewee_log import install_peewee_sql_log
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.utils import singleton
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.serviceapi.backend.repo.schema import (
    ChecklistRunM,
    ChecklistStepM,
    DeployActionEventM,
    HealthcheckM,
    HealthStatusEventM,
    MachineHealthcheckM,
    MachineM,
    RuntimeSettingM,
    database,
)


class DB(Protocol):

    def get(self) -> PostgresqlDatabase:
        ...

    def get_psycopg2_connection(self):
        ...


@dataclass
class _Config:
    user: str
    password: str
    host: str = "localhost"
    port: int = 5432
    database: str = "allgreen"


@bean(cfg=("pgdb", _Config))
class DBImpl(DB):
    logger_service: LoggerService

    def init(self, **kwargs):
        database.init(
            self.cfg.database,
            host=self.cfg.host,
            port=self.cfg.port,
            user=self.cfg.user,
            password=self.cfg.password,
        )
        # A failed statement otherwise leaves this thread's connection aborted,
        # and the next query on that thread fails until the process restarts.
        database.autorollback = True
        install_peewee_sql_log(database, self.logger_service)
        _connect(database)
        database.create_tables(
            [MachineM, HealthcheckM, MachineHealthcheckM, RuntimeSettingM, ChecklistRunM, ChecklistStepM,
             HealthStatusEventM, DeployActionEventM],
            safe=True,
        )

    @singleton()
    def get(self) -> PostgresqlDatabase:
        return database

    @singleton()
    def get_psycopg2_connection(self):
        database.connect(reuse_if_open=True)
        return database.connection()


def _connect(database):
    last = None
    for _ in range(30):
        try:
            database.connect(reuse_if_open=True)
            return
        except Exception as ex:
            last = ex
            time.sleep(1)
    raise last