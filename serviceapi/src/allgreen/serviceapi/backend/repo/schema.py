from peewee import *
from src.mybootstrap_core_itskovichanton.orm import entity

from src.allgreen.serviceapi.backend.entity.common import Machine, HealthcheckResult

# Параметры подключения задаёт DBImpl из config.yml (pgdb) при старте приложения.
database = PostgresqlDatabase(None)


class UnknownField(object):
    def __init__(self, *_, **__): pass


class BaseModel(Model):
    class Meta:
        database = database



@entity(HealthcheckResult)
class HealthcheckM(BaseModel):
    result = CharField(null=True)
    service_name = CharField(primary_key=True)
    time = DateTimeField()
    disabled = BooleanField()
    sentry_project_id = IntegerField()
    sentry_key = CharField(null=True)
    time_treshold_min = IntegerField()
    ignore_by_substr = CharField()

    class Meta:
        table_name = 'healthcheck'


@entity(HealthcheckResult)
class MachineHealthcheckM(BaseModel):
    result = CharField(null=True)
    ip = CharField(primary_key=True)
    time = DateTimeField()

    class Meta:
        table_name = 'machine_healthcheck'


@entity(Machine)
class MachineM(BaseModel):
    description = CharField(null=True)
    env = CharField(null=True)
    ip = CharField(primary_key=True)
    name = CharField(null=True)
    country = CharField(null=True)

    class Meta:
        table_name = 'machine'
