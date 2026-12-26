import time
from dataclasses import dataclass
from typing import Protocol

from paprika import singleton
from peewee import PostgresqlDatabase
from src.allgreen.db.peewee_log import install_peewee_sql_log
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminapi.backend.repo.machine_catalog import service_database
from src.allgreen.adminapi.backend.repo.schema import (
    AuditMsgM,
    CategoryM,
    DictUserPermissionM,
    DictUserStatusM,
    QuickAccessM,
    ServiceGroupM,
    ServiceContactM,
    ServiceLinkM,
    ServiceM,
    ServiceWorkgroupM,
    MachineDutyLogM,
    MachineDutyM,
    ServiceDutyM,
    UserM,
    UserPermissionM,
    UserServiceRolesM,
    database,
)


class DB(Protocol):

    def get(self) -> PostgresqlDatabase:
        ...

    def get_psycopg2_connection(self):
        ...

    def exec_sql(self, query, params) -> list[dict]:
        ...


@dataclass
class _Config:
    user: str
    password: str
    host: str = "localhost"
    port: int = 5432
    database: str = "allgreen_admin"
    service_database: str = "allgreen"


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
        # and the next request, including sign-in, fails until the process restarts.
        database.autorollback = True
        install_peewee_sql_log(database, self.logger_service)
        _connect(database)
        service_database.init(
            self.cfg.service_database,
            host=self.cfg.host,
            port=self.cfg.port,
            user=self.cfg.user,
            password=self.cfg.password,
        )
        service_database.autorollback = True
        _connect(service_database)
        database.create_tables([
            ServiceGroupM, CategoryM, DictUserPermissionM, DictUserStatusM, ServiceM, ServiceLinkM,
            ServiceContactM, ServiceWorkgroupM, UserM,
            UserPermissionM, UserServiceRolesM, AuditMsgM, QuickAccessM, MachineDutyM, MachineDutyLogM,
            ServiceDutyM,
        ], safe=True)
        # create_tables does not add columns to an existing table. Migration 024 adds it on a stand.
        database.execute_sql("ALTER TABLE service ADD COLUMN IF NOT EXISTS info_synced_at timestamptz")

    @singleton
    def get(self) -> PostgresqlDatabase:
        return database

    @singleton
    def get_psycopg2_connection(self):
        database.connect(reuse_if_open=True)
        return database.connection()

    def exec_sql(self, query, params) -> list[dict]:
        result = []
        qr = self.get().execute_sql(sql=query, params=params)
        for r in qr:
            row = {}
            for i in range(len(qr.description)):
                row[qr.description[i].name] = r[i]
            result.append(row)
        return result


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
