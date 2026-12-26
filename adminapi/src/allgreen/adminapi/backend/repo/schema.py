from dataclasses import dataclass

from peewee import *
from playhouse.postgres_ext import ArrayField
from src.mybootstrap_core_itskovichanton.orm import entity
from src.mybootstrap_core_itskovichanton.utils import hashed
from src.mybootstrap_pyauth_itskovichanton.entities import User

from src.allgreen.adminapi.backend.entity.common import UserStatus, UserPermission, Category, Service, ServiceGroup, AuditMsg, \
    QuickAccess

# DBImpl binds the connection from config.yml (pgdb) when the process starts.
database = PostgresqlDatabase(None)


class UnknownField(object):
    def __init__(self, *_, **__): pass


class BaseModel(Model):
    class Meta:
        database = database


@entity(ServiceGroup)
class ServiceGroupM(BaseModel):
    id = BigAutoField()
    name = CharField(unique=True)

    class Meta:
        table_name = 'service_group'


@entity(Category)
class CategoryM(BaseModel):
    id = BigAutoField()
    name = CharField(unique=True)
    strid = CharField(null=True, unique=True)

    class Meta:
        table_name = 'category'


@entity(UserPermission)
class DictUserPermissionM(BaseModel):
    id = BigAutoField()
    name = CharField(unique=True)

    class Meta:
        table_name = 'dict_user_permission'


@entity(UserStatus)
class DictUserStatusM(BaseModel):
    id = BigAutoField()
    name = CharField(unique=True)

    class Meta:
        table_name = 'dict_user_status'


@entity(Service)
class ServiceM(BaseModel):
    id = BigAutoField()
    group = ForeignKeyField(column_name='group_id', field='id', model=ServiceGroupM)
    deploy_name = CharField(null=True)
    category = ForeignKeyField(column_name='category_id', field='id', model=CategoryM, null=True)
    created_at = DateField()
    description = CharField(null=True)
    repo_url = CharField(unique=True)
    longread = TextField(null=True)
    name = CharField(unique=True)
    tags = ArrayField(CharField, null=True)
    title = CharField(unique=True)
    info_synced_at = DateTimeField(null=True)

    @staticmethod
    def get_short_fields():
        return [ServiceM.id, ServiceM.group, ServiceM.deploy_name, ServiceM.category, ServiceM.created_at,
                ServiceM.description, ServiceM.title,
                ServiceM.repo_url, ServiceM.name, ServiceM.tags]

    class Meta:
        table_name = 'service'


class ServiceLinkM(BaseModel):
    id = BigAutoField()
    service = ForeignKeyField(column_name='service_id', field='id', model=ServiceM, on_delete='CASCADE')
    title = CharField(max_length=200)
    url = CharField(max_length=2000)
    position = IntegerField(default=0)

    class Meta:
        table_name = 'service_link'
        indexes = (
            (('service', 'position'), False),
        )


class ServiceContactM(BaseModel):
    id = BigAutoField()
    service = ForeignKeyField(column_name='service_id', field='id', model=ServiceM, on_delete='CASCADE')
    name = CharField(max_length=200)
    description = CharField(max_length=2000, null=True)
    telegram = CharField(max_length=200, null=True)
    position = IntegerField(default=0)

    class Meta:
        table_name = 'service_contact'
        indexes = (
            (('service', 'position'), False),
        )


class ServiceWorkgroupM(BaseModel):
    id = BigAutoField()
    service = ForeignKeyField(column_name='service_id', field='id', model=ServiceM, on_delete='CASCADE')
    title = CharField(max_length=200)
    telegram = CharField(max_length=200, null=True)
    position = IntegerField(default=0)

    class Meta:
        table_name = 'service_workgroup'
        indexes = (
            (('service', 'position'), False),
        )


@entity(User)
class UserM(BaseModel):
    id = BigAutoField()
    additional_contact = CharField(null=True, unique=True)
    created_at = DateTimeField(constraints=[SQL("DEFAULT now()")], null=True)
    deleted_at = DateTimeField(null=True)
    email = CharField(unique=True)
    name = CharField()
    role = CharField(null=True)
    status = ForeignKeyField(column_name='status_id', constraints=[SQL("DEFAULT 1")], field='id', model=DictUserStatusM)
    username = CharField(unique=True)
    telegram_username = CharField(null=True, unique=True)
    telegram_chat_id = BigIntegerField(null=True)
    avatar_key = CharField(null=True)
    timezone = CharField(null=True)

    @staticmethod
    def get_public_fields():
        return [UserM.id, UserM.additional_contact, UserM.created_at, UserM.deleted_at, UserM.email, UserM.name,
                UserM.role, UserM.status, UserM.username, UserM.telegram_username, UserM.timezone]

    class Meta:
        table_name = 'user'


class SystemSettingM(BaseModel):
    key = CharField(primary_key=True)
    value = TextField(null=True)

    class Meta:
        table_name = 'system_setting'


class UserMachineRolesM(BaseModel):
    ip = CharField()
    user_id = IntegerField(null=True)
    user_role = CharField()

    class Meta:
        table_name = 'user_machine_roles'
        primary_key = False


DUTY_ROLE_PRIMARY = 'primary'
DUTY_ROLE_BACKUP = 'backup'


class MachineDutyM(BaseModel):
    ip = CharField(max_length=255)
    user_id = IntegerField()
    role = TextField(default=DUTY_ROLE_PRIMARY)
    assigned_by = IntegerField(null=True)
    assigned_at = DateTimeField(null=True)

    class Meta:
        table_name = 'machine_duty'
        primary_key = CompositeKey('ip', 'user_id')


class ServiceDutyM(BaseModel):
    service_id = BigIntegerField()
    user_id = IntegerField()
    role = TextField(default=DUTY_ROLE_PRIMARY)
    assigned_by = IntegerField(null=True)
    assigned_at = DateTimeField(null=True)

    class Meta:
        table_name = 'service_duty'
        primary_key = CompositeKey('service_id', 'user_id')


class MachineDutyLogM(BaseModel):
    id = AutoField()
    ip = CharField(max_length=255, index=True)
    user_id = IntegerField(null=True)
    actor_id = IntegerField(null=True)
    text = TextField()
    created_at = DateTimeField(null=True)

    class Meta:
        table_name = 'machine_duty_log'


class UserPermissionM(BaseModel):
    permission_id = IntegerField()
    user_id = IntegerField()

    class Meta:
        table_name = 'user_permission'
        primary_key = False


@hashed
@dataclass
class _UserServiceRole:
    user: User = None
    role: str = None


@entity(_UserServiceRole)
class UserServiceRolesM(BaseModel):
    service_id = IntegerField(null=True)
    user_id = IntegerField(null=True)
    user_role = CharField()

    class Meta:
        table_name = 'user_service_roles'
        primary_key = False


@entity(AuditMsg)
class AuditMsgM(BaseModel):
    id = BigAutoField()
    message = CharField()
    hook = CharField(null=True)
    time = DateTimeField(constraints=[SQL("DEFAULT now()")])

    class Meta:
        table_name = 'audit'


@entity(QuickAccess)
class QuickAccessM(BaseModel):
    pin = CharField()
    updated_at = DateTimeField(null=True)
    user = ForeignKeyField(column_name='user_id', field='id', model=UserM, null=True)

    class Meta:
        table_name = 'quick_access'
        primary_key = False
