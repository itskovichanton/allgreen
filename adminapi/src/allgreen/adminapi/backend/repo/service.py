from typing import Protocol

from peewee import SQL, fn
from src.mybootstrap_core_itskovichanton.orm import to_real_entity
from src.mybootstrap_core_itskovichanton.utils import is_listable
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminapi.backend.entity.common import SearchServiceQuery, ServiceTeammate, Service
from src.allgreen.adminapi.backend.repo.db import DB
from src.allgreen.adminapi.backend.repo.schema import UserM, ServiceM, CategoryM, ServiceGroupM, \
    UserServiceRolesM, ServiceContactM, ServiceWorkgroupM


def _user_field(account, name: str):
    if account is None:
        return None
    value = getattr(account, name, None)
    if isinstance(value, str):
        value = value.strip() or None
    return value


class ServiceRepo(Protocol):

    def get_team(self, service: str):
        ...

    def search_services(self, q: SearchServiceQuery = None) -> list[Service]:
        ...


def _select_services(q: SearchServiceQuery):
    return ServiceM.select(*ServiceM.get_short_fields(), ServiceGroupM, CategoryM) if q.short \
        else ServiceM.select(ServiceM, ServiceGroupM, CategoryM)


@bean
class ServiceRepoImpl(ServiceRepo):
    db: DB

    def search_services(self, q: SearchServiceQuery = None) -> list[Service]:
        r = self._search_services(q)
        if not r:
            return r

        service_dict = {x.id: x for x in r}
        for x in self._get_teams(list(service_dict.keys())) or []:
            service = service_dict[x.service_id]
            if service.team is None:
                service.team = {}
            account = x.userm
            avatar_key = getattr(account, "avatar_key", None)
            if isinstance(getattr(account, "__dict__", None), dict):
                account.__dict__.pop("avatar_key", None)
            service.team[x.user_id] = ServiceTeammate(
                account=account,
                service_role=x.user_role,
                email=_user_field(account, "email"),
                additional_contact=_user_field(account, "additional_contact"),
                telegram_username=_user_field(account, "telegram_username"),
                has_avatar=bool(isinstance(avatar_key, str) and avatar_key.strip()),
            )

        for service in r:

            if service.team:
                service.team = list(service.team.values())
                service.team.sort(key=lambda t: t.account.id)
            else:
                service.team = []

        if not (q and q.short):
            self._attach_contacts(service_dict)
        return r

    @staticmethod
    def _attach_contacts(services: dict):
        for service in services.values():
            service.contacts = []
            service.workgroups = []
        ids = list(services.keys())
        contacts = (ServiceContactM
                    .select()
                    .where(ServiceContactM.service << ids)
                    .order_by(ServiceContactM.position, ServiceContactM.id))
        for row in contacts:
            services[row.service_id].contacts.append(
                {"name": row.name, "description": row.description, "telegram": row.telegram})
        workgroups = (ServiceWorkgroupM
                      .select()
                      .where(ServiceWorkgroupM.service << ids)
                      .order_by(ServiceWorkgroupM.position, ServiceWorkgroupM.id))
        for row in workgroups:
            services[row.service_id].workgroups.append({"title": row.title, "telegram": row.telegram})

    @to_real_entity
    def _get_teams(self, service_ids):
        return (UserServiceRolesM
                .select(UserServiceRolesM.service_id, UserServiceRolesM.user_id, UserServiceRolesM.user_role,
                        *UserM.get_public_fields(), UserM.avatar_key)
                .join(UserM, on=(UserM.id == UserServiceRolesM.user_id))
                .where(UserServiceRolesM.service_id << service_ids))

    @to_real_entity
    def _search_services(self, q: SearchServiceQuery = None):
        r = _select_services(q)
        r = (r.join(ServiceGroupM, on=(ServiceGroupM.id == ServiceM.group))
             .join(CategoryM, on=(CategoryM.id == ServiceM.category)))

        if not q:
            return r
        if q.limit:
            r = r.limit(q.limit)
        if q.id:
            r = r.where(ServiceM.id == q.id)
        else:
            if q.name:
                if is_listable(q.name):
                    r = r.where(ServiceM.name << q.name)
                else:
                    r = r.where(ServiceM.name == q.name)
            if q.category_id:
                r = r.where(CategoryM.id == q.category_id)
            if q.group_id:
                r = r.where(ServiceGroupM.id == q.group_id)
            if q.query:
                query_upper = q.query.upper()
                r = r.where(fn.Upper(ServiceM.name).contains(query_upper) |
                            fn.Upper(ServiceM.title).contains(query_upper) |
                            fn.Upper(ServiceM.description).contains(query_upper) |
                            fn.Upper(CategoryM.name).contains(query_upper) |
                            SQL(
                                "EXISTS (SELECT 1 FROM unnest(COALESCE(tags, ARRAY[]::text[])) AS tag "
                                "WHERE upper(tag) LIKE %s)",
                                (f"%{query_upper}%",),
                            ) |
                            fn.Upper(ServiceGroupM.name).contains(query_upper))

        return r

    def get_team(self, service: str):

        q = """select u.id, u.username, u.name, usr.user_role, u.email, u.additional_contact, u.telegram_username
        from public.user u
        inner join public.user_service_roles usr on usr.user_id=u.id
        inner join public.service s on s.id=usr.service_id
        where s.name = %s"""

        return self.db.exec_sql(query=q, params=[service])
