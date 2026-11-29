from dataclasses import dataclass
from typing import Protocol

import requests
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_fastapi_itskovichanton.utils import parse_response
from src.mybootstrap_pyauth_itskovichanton.entities import AuthArgs


@dataclass
class _Config:
    s2s: AuthArgs = None


class Replicas(Protocol):

    def get_info(self, replica_url):
        ...


@bean(config=("replicas", _Config, _Config()))
class ReplicasImpl(Replicas):

    def init(self, **kwargs):
        self._session = requests.Session()
        if self.config.s2s:
            self._session.auth = (self.config.s2s.username, self.config.s2s.password)
        self._session.timeout = 5

    def get_info(self, replica_url):
        return parse_response(self._session.get(timeout=20, url=f"{replica_url}/info"))
