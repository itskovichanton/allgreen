from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminapi.backend.repo.db import DB


class MachineRepo(Protocol):

    def get_team(self, ip: str):
        ...


@bean
class MachineRepoImpl(MachineRepo):
    db: DB

    def get_team(self, ip: str):
        q = """select u.id, u.username, u.email, u.name, u.telegram_username, usr.user_role,
        (u.avatar_key is not null and btrim(u.avatar_key) <> '') as has_avatar,
        exists (
            select 1 from public.user_permission up
            inner join public.dict_user_permission d on d.id = up.permission_id
            where up.user_id = u.id and d.name = 'take_machine_duty'
        ) as can_take_duty
        from public.user u
        inner join public.user_machine_roles usr on usr.user_id=u.id
        where usr.ip = %s"""

        return self.db.exec_sql(query=q, params=[ip])
