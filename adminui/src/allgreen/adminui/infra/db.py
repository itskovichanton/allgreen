"""SQLite в work/<profile>/db.sqlite."""

import os

from peewee import AutoField, CharField, DatabaseProxy, Model, SqliteDatabase
from src.mybootstrap_core_itskovichanton.utils import md5
from src.mybootstrap_ioc_itskovichanton.config import ConfigService
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminui.roles import PROTECTED_ADMIN_USERNAME, ROLE_ADMIN, ROLE_MANAGER

db_proxy = DatabaseProxy()


class AccountRow(Model):
    """Строка таблицы users. Доменная модель — User из pyauth (Session.account)."""

    id = AutoField()
    username = CharField(unique=True)
    name = CharField(null=True)
    password = CharField()
    role = CharField(null=True)

    class Meta:
        database = db_proxy
        table_name = "users"


@bean
class Database:
    config_service: ConfigService

    def init(self):
        path = os.path.join(self.config_service.dir(), "db.sqlite")
        self.db = SqliteDatabase(path)
        db_proxy.initialize(self.db)
        self.db.connect(reuse_if_open=True)
        self.db.create_tables([AccountRow])
        self._seed()

    def _seed(self):
        seeds = (
            (PROTECTED_ADMIN_USERNAME, "Антон Ицкович", "KovAnton26", ROLE_ADMIN),
            ("abelokonov", "Алексей Белоконов", "BeloAlex26", ROLE_MANAGER),
        )
        for username, name, password, role in seeds:
            row = AccountRow.get_or_none(AccountRow.username == username)
            if row:
                continue
            AccountRow.create(
                username=username,
                name=name,
                password=md5(password),
                role=role,
            )

        # aitskovich всегда admin (в т.ч. после старых сидов с regular-user)
        admin = AccountRow.get_or_none(AccountRow.username == PROTECTED_ADMIN_USERNAME)
        if admin and admin.role != ROLE_ADMIN:
            admin.role = ROLE_ADMIN
            admin.save()

        # устаревшая роль regular-user → manager
        (
            AccountRow.update(role=ROLE_MANAGER)
            .where(
                (AccountRow.username != PROTECTED_ADMIN_USERNAME)
                & (
                    AccountRow.role.is_null()
                    | (AccountRow.role == "")
                    | (AccountRow.role == "regular-user")
                )
            )
            .execute()
        )
