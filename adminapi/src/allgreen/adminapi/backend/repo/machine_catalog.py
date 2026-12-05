from peewee import BooleanField, CharField, IntegerField, Model, PostgresqlDatabase

# The machine table lives in the service database, not in allgreen_admin.
service_database = PostgresqlDatabase(None)


class MachineCatalogM(Model):
    ip = CharField(primary_key=True, max_length=255)
    name = CharField(max_length=200, null=True)
    description = CharField(max_length=500, null=True)
    env = CharField(null=True)
    category = CharField(null=True)
    agent_port = IntegerField(default=4001)
    agent_username = CharField(max_length=200, null=True)
    agent_password = CharField(max_length=500, null=True)
    healthcheck_enabled = BooleanField(default=True)

    class Meta:
        database = service_database
        table_name = "machine"
