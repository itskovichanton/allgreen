from peewee import *
from src.mybootstrap_core_itskovichanton.orm import entity

from src.allgreen.serviceapi.backend.entity.common import Machine, HealthcheckResult

# DBImpl binds the connection from config.yml (pgdb) when the process starts.
database = PostgresqlDatabase(None)


class UnknownField(object):
    def __init__(self, *_, **__): pass


class BaseModel(Model):
    class Meta:
        database = database



@entity(HealthcheckResult)
class HealthcheckM(BaseModel):
    result = TextField(null=True)
    service_name = CharField(primary_key=True)
    time = DateTimeField()
    disabled = BooleanField(null=True)
    sentry_project_id = IntegerField(null=True)
    sentry_key = CharField(null=True)
    time_treshold_min = IntegerField(null=True)
    ignore_by_substr = CharField(null=True)

    class Meta:
        table_name = 'healthcheck'


@entity(HealthcheckResult)
class MachineHealthcheckM(BaseModel):
    result = TextField(null=True)
    ip = CharField(primary_key=True)
    time = DateTimeField()

    class Meta:
        table_name = 'machine_healthcheck'


class ChecklistRunM(BaseModel):
    service_name = TextField()
    display_name = TextField()
    checklist = TextField()
    day = DateField()
    title = TextField()
    status = CharField()
    started_at = DateTimeField(null=True)
    updated_at = DateTimeField()
    timezone = CharField(null=True)

    class Meta:
        table_name = 'checklist_run'
        primary_key = CompositeKey('service_name', 'checklist', 'day')


class ChecklistStepM(BaseModel):
    service_name = TextField()
    checklist = TextField()
    day = DateField()
    step_name = TextField()
    action = TextField(default='')
    kind = CharField(default='calendar')
    expected_at = CharField(default='')
    tolerance_min = IntegerField(null=True)
    gap_hours = DoubleField(null=True)
    schedule = CharField(default='')
    due_weekday = IntegerField(default=0)
    due_day = IntegerField(default=1)
    due_month = IntegerField(default=1)
    actual_at = DateTimeField(null=True)
    result = TextField(default='')
    status = CharField()
    sort = IntegerField(default=0)

    class Meta:
        table_name = 'checklist_step'
        primary_key = CompositeKey('service_name', 'checklist', 'day', 'step_name')


class HealthStatusEventM(BaseModel):
    id = AutoField()
    card_key = TextField()
    service = TextField(default='')
    category = TextField(default='')
    name = TextField(default='')
    checker = TextField(default='')
    machine_ip = TextField(default='')
    status = TextField()
    message = TextField(default='')
    at = DateTimeField()

    class Meta:
        table_name = 'health_status_event'
        indexes = (
            (('service', 'at'), False),
            (('card_key', 'at'), False),
        )


class DeployActionEventM(BaseModel):
    id = AutoField()
    service = TextField(default='')
    category = TextField(default='')
    name = TextField(default='')
    action = TextField()
    status = TextField()
    actor = TextField(default='')
    reason = TextField(default='')
    error = TextField(default='')
    details = TextField(default='')
    machine_ip = TextField(default='')
    systemd_name = TextField(default='')
    env = TextField(default='')
    started_at = DateTimeField()
    finished_at = DateTimeField(null=True)

    class Meta:
        table_name = 'deploy_action_event'
        indexes = (
            (('service', 'started_at'), False),
            (('systemd_name', 'started_at'), False),
        )


class RuntimeSettingM(BaseModel):
    key = CharField(primary_key=True)
    value = TextField()

    class Meta:
        table_name = 'runtime_setting'


@entity(Machine)
class MachineM(BaseModel):
    description = CharField(max_length=500, null=True)
    env = CharField(null=True)
    ip = CharField(max_length=255, primary_key=True)
    name = CharField(max_length=200, null=True)
    category = CharField(null=True)
    agent_port = IntegerField(default=4001)
    agent_username = CharField(max_length=200, null=True)
    agent_password = CharField(max_length=500, null=True)
    healthcheck_enabled = BooleanField(default=True)

    class Meta:
        table_name = 'machine'
