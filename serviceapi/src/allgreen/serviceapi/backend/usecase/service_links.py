import json
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlparse

from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.serviceapi.backend.apis.paas import PaaS, PaasUser
from src.allgreen.serviceapi.backend.entity.common import Deploy
from src.allgreen.serviceapi.backend.repo.db import DB
from src.allgreen.serviceapi.backend.usecase.healthcheck_settings import HealthcheckSettings
from src.allgreen.serviceapi.backend.usecase.list_deploys import ListDeploysUseCase


@dataclass
class LinkEndpoint:
    url: str
    name: str = None
    success_count: int = 0
    fail_count: int = 0
    error_response_count: int = 0
    response_statuses: dict = field(default_factory=dict)
    avg_time: float = 0
    max_time: float = 0
    ago_sec: float = None
    problem: bool = None
    detail: str = None


@dataclass
class LinkContact:
    name: str = None
    username: str = None
    role: str = None
    email: str = None
    additional_contact: str = None
    telegram_username: str = None


@dataclass
class LinkNode:
    id: str
    title: str
    address: str
    kind: str
    service_name: str = None
    author: str = None
    category_code: str = None
    env: str = None
    description: str = None
    contact: LinkContact = None
    available: bool = None


@dataclass
class LinkEdge:
    id: str
    # Arrow: from the called address to the service that makes the request.
    source: str
    target: str
    endpoints: list[LinkEndpoint] = field(default_factory=list)


@dataclass
class ServiceLinks:
    nodes: list[LinkNode] = field(default_factory=list)
    edges: list[LinkEdge] = field(default_factory=list)


def _text(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _ip(machine) -> str:
    if machine is None:
        return ""
    if isinstance(machine, str):
        return machine.strip()
    return _text(getattr(machine, "ip", None))


def _prepare_url(url: str, ip: str) -> str:
    return url.replace("localhost", ip).replace("127.0.0.1", ip)


def _endpoint(host: str, port: int) -> str:
    return f"{host}:{port}"


def _target_of(url: str, machine_ip: str):
    prepared = _prepare_url(url, machine_ip)
    parsed = urlparse(prepared)
    host = parsed.hostname
    if not host:
        return None
    if parsed.port:
        port = parsed.port
    else:
        port = 443 if parsed.scheme == "https" else 80
    shown_port = f":{port}" if parsed.port or port not in (80, 443) else ""
    origin = f"{parsed.scheme}://{host}{shown_port}" if parsed.scheme else _endpoint(host, port)
    return _endpoint(host, port), origin


def _as_stats(output):
    if isinstance(output, dict):
        data = output
    elif isinstance(output, str):
        try:
            data = json.loads(output)
        except (TypeError, ValueError):
            return None
    else:
        return None
    if not isinstance(data, dict):
        return None
    for value in data.values():
        if isinstance(value, dict) and ("stats_by_url" in value or "main-url-availability" in value):
            return data
    return None


def _outgoing_stats(result: dict):
    for item in (result or {}).get("results") or []:
        if not isinstance(item, dict) or item.get("checker") != "_outcoming_requests_stats":
            continue
        data = _as_stats(item.get("output"))
        if data:
            return data
    return None


def _num(value, default=0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _statuses(value) -> dict:
    if not isinstance(value, dict):
        return {}
    out = {}
    for code, count in value.items():
        out[str(code)] = int(_num(count))
    return out


def _is_true(value) -> bool:
    return value is True or (isinstance(value, str) and value.strip().lower() == "true")


def _main_unavailable(hc: dict) -> bool:
    main = hc.get("main-url-availability")
    if not isinstance(main, dict):
        return False
    return _text(main.get("status")).lower() == "unavailable"


def _endpoint_stat(url: str, stats: dict, name: str, unavailable: bool) -> LinkEndpoint:
    problem = (
            _is_true(stats.get("connection_problem_actual"))
            or _is_true(stats.get("err_response_problem_actual"))
            or unavailable
    )
    return LinkEndpoint(
        url=url,
        name=_text(name) or None,
        success_count=int(_num(stats.get("connection_success_count"))),
        fail_count=int(_num(stats.get("connection_fail_count"))),
        error_response_count=int(_num(stats.get("err_response_count"))),
        response_statuses=_statuses(stats.get("response_statuses")),
        avg_time=_num(stats.get("avg_time")),
        max_time=_num(stats.get("max_time")),
        ago_sec=stats.get("ago_sec") if stats.get("ago_sec") is not None else None,
        problem=True if problem else None,
    )


def _collect_calls(data: dict, machine_ip: str):
    calls = []
    for name, hc in data.items():
        if not isinstance(hc, dict):
            continue
        label = _text(name)
        unavailable = _main_unavailable(hc)
        urls = hc.get("stats_by_url") or {}
        if isinstance(urls, dict) and urls:
            for url, stats in urls.items():
                if not isinstance(stats, dict):
                    continue
                target = _target_of(url, machine_ip)
                if not target:
                    continue
                calls.append((target[0], target[1], _prepare_url(url, machine_ip), stats, label, unavailable))
            continue
        main = hc.get("main-url-availability")
        if isinstance(main, dict) and main.get("host"):
            port = main.get("port") or 80
            raw = f"http://{main['host']}:{port}"
            target = _target_of(raw, machine_ip)
            if target:
                calls.append((target[0], target[1], target[1], {}, label, unavailable))
    return calls


def build_service_links(deploys: list[Deploy]) -> ServiceLinks:
    by_address: dict[str, LinkNode] = {}
    for deploy in deploys or []:
        ip = _ip(deploy.machine)
        port = _text(deploy.port)
        if not ip or not port or deploy.connection_error:
            continue
        address = _endpoint(ip, port)
        machine = deploy.machine
        category = ""
        machine_env = ""
        if machine is not None and not isinstance(machine, str):
            category = _text(getattr(machine, "category", None)).lower()
            machine_env = _text(getattr(machine, "env", None))
        by_address[address] = LinkNode(
            id=address,
            title=_text(deploy.name) or address,
            address=address,
            kind="service",
            service_name=_text(deploy.name) or None,
            author=_text(deploy.author) or None,
            category_code=category or None,
            env=_text(deploy.env) or machine_env or None,
        )

    nodes: dict[str, LinkNode] = {}
    edges: dict[tuple[str, str], LinkEdge] = {}

    def node_for(address: str, origin: str) -> LinkNode:
        known = by_address.get(address)
        if known:
            nodes[address] = known
            return known
        created = nodes.get(address)
        if created:
            return created
        created = LinkNode(id=address, title=origin, address=origin, kind="external")
        nodes[address] = created
        return created

    for deploy in deploys or []:
        ip = _ip(deploy.machine)
        port = _text(deploy.port)
        hc = deploy.healthcheck_result
        if not ip or not port or not hc or not isinstance(hc.result, dict):
            continue
        caller = _endpoint(ip, port)
        data = _outgoing_stats(hc.result)
        if not data:
            continue
        for callee, origin, url, stats, name, unavailable in _collect_calls(data, ip):
            if callee == caller:
                continue
            node_for(caller, caller)
            node_for(callee, origin)
            key = (callee, caller)
            edge = edges.get(key)
            if not edge:
                edge = LinkEdge(id=f"{callee}->{caller}", source=callee, target=caller)
                edges[key] = edge
            edge.endpoints.append(_endpoint_stat(url, stats, name, unavailable))

    for deploy in deploys or []:
        ip = _ip(deploy.machine)
        port = _text(deploy.port)
        hc = deploy.healthcheck_result
        if not ip or not port or not hc or not isinstance(hc.result, dict):
            continue
        caller = _endpoint(ip, port)
        if caller not in by_address and caller not in nodes:
            continue
        _attach_resources(nodes, edges, by_address, caller, hc.result, ip)

    for address, node in by_address.items():
        nodes.setdefault(address, node)

    return ServiceLinks(nodes=list(nodes.values()), edges=list(edges.values()))


def _checker(result: dict, name: str):
    for item in (result or {}).get("results") or []:
        if isinstance(item, dict) and item.get("checker") == name:
            return item
    return None


def _json_output(item):
    if not isinstance(item, dict):
        return None
    output = item.get("output")
    if isinstance(output, dict):
        return output
    if isinstance(output, str):
        try:
            data = json.loads(output)
        except (TypeError, ValueError):
            return None
        return data if isinstance(data, dict) else None
    return None


def _resource_of(url: str):
    parsed = urlparse(_text(url))
    host = parsed.hostname
    if not host:
        return None
    scheme = (parsed.scheme or "").lower()
    if parsed.port:
        port = parsed.port
    elif scheme in ("redis", "rediss"):
        port = 6379
    elif scheme.startswith("firebird"):
        port = 3050
    elif scheme in ("postgres", "postgresql"):
        port = 5432
    else:
        return None
    if scheme in ("redis", "rediss"):
        kind, title = "redis", "Redis"
    elif scheme.startswith("firebird"):
        kind, title = "database", "Firebird"
    elif scheme in ("postgres", "postgresql"):
        kind, title = "database", "Postgres"
    else:
        kind, title = "database", "Database"
    return _endpoint(host, port), url.strip(), kind, title


def _seconds_from_ms(value) -> float:
    return _num(value) / 1000.0


def _db_available(result: dict):
    item = _checker(result, "_check_db")
    if not item:
        return None
    output = _text(item.get("output")).lower()
    if "not configured" in output:
        return None
    if item.get("passed") is False or "failed" in output or "fatal" in output:
        return False
    return True


def _db_detail(data: dict) -> str:
    stats = data.get("stats") if isinstance(data.get("stats"), dict) else {}
    parts = []
    count = int(_num(stats.get("count")))
    if count:
        parts.append(f"queries: {count}")
        parts.append(
            f"avg: {_seconds_from_ms(stats.get('avg')):.2f} s, "
            f"max: {_seconds_from_ms(stats.get('max')):.2f} s"
        )
    longest = stats.get("most_long_requests")
    if isinstance(longest, list) and longest:
        first = longest[0]
        if isinstance(first, dict) and _text(first.get("name")):
            parts.append(f"slow: {_text(first.get('name'))[:180]}")
    obtain = data.get("obtain_connection")
    if isinstance(obtain, dict) and obtain.get("avg_attempts") is not None:
        parts.append(f"connection attempts: {_num(obtain.get('avg_attempts')):.0f}")
    return ", ".join(parts)


def _remember_available(node: LinkNode, available):
    if available is False:
        node.available = False
    elif node.available is None and available is not None:
        node.available = available


def _resource_node(nodes: dict, services: dict, address: str, origin: str, kind: str, title: str, available,
                   detail: str):
    service = services.get(address)
    if service:
        nodes[address] = service
        return service
    node = nodes.get(address)
    if node is None or node.kind == "external":
        node = LinkNode(
            id=address,
            title=title,
            address=origin,
            kind=kind,
            available=available,
            description=detail or None,
        )
        nodes[address] = node
        return node
    if node.kind in ("database", "redis"):
        _remember_available(node, available)
        if detail and not _text(node.description):
            node.description = detail
    return node


def _link_resource(nodes, edges, services, caller: str, address: str, origin: str, kind: str, title: str,
                   available, detail: str):
    if not address or address == caller:
        return
    _resource_node(nodes, services, address, origin, kind, title, available, detail)
    nodes.setdefault(caller, services.get(caller) or nodes.get(caller))
    key = (address, caller)
    edge = edges.get(key)
    if not edge:
        edge = LinkEdge(id=f"{address}->{caller}", source=address, target=caller)
        edges[key] = edge
    edge.endpoints.append(LinkEndpoint(
        url=origin,
        name=title,
        problem=True if available is False else None,
        detail=detail or None,
    ))


def _attach_resources(nodes, edges, services, caller: str, result: dict, machine_ip: str):
    redis_item = _checker(result, "_check_redis")
    redis = _json_output(redis_item)
    if redis and _text(redis.get("address")):
        # localhost in config means Redis on the same machine as the service. Substitute its IP like HTTP calls.
        parsed = _resource_of(_prepare_url(_text(redis.get("address")), machine_ip))
        if parsed:
            available = redis.get("available")
            if not isinstance(available, bool):
                available = None if redis_item.get("passed") is None else bool(redis_item.get("passed"))
            state = "available" if available is not False else "unavailable"
            _link_resource(nodes, edges, services, caller, parsed[0], parsed[1], parsed[2], parsed[3],
                           available, state)

    db = _json_output(_checker(result, "_db_stats"))
    if db and _text(db.get("address")):
        parsed = _resource_of(db.get("address"))
        if parsed:
            _link_resource(nodes, edges, services, caller, parsed[0], parsed[1], parsed[2], parsed[3],
                           _db_available(result), _db_detail(db))


def _place_keys(place: str) -> set[str]:
    raw = _text(place)
    if not raw:
        return set()
    keys = {raw, raw.rstrip("/")}
    parsed = urlparse(raw if "://" in raw else f"http://{raw}")
    host = parsed.hostname
    if host:
        try:
            if parsed.port:
                keys.add(f"{host}:{parsed.port}")
                keys.add(f"http://{host}:{parsed.port}")
                keys.add(f"https://{host}:{parsed.port}")
            else:
                keys.add(host)
        except:
            keys.add(host)
    return {key.lower() for key in keys if key}


def _title_is_placeholder(node: LinkNode) -> bool:
    title = _text(node.title).lower()
    if not title:
        return True
    keys = _place_keys(node.id) | _place_keys(node.address)
    return title in keys


def _contact_from_user(user: PaasUser) -> LinkContact | None:
    if user is None:
        return None
    contact = LinkContact(
        name=_text(user.name) or None,
        username=_text(user.username) or None,
        role=_text(user.role) or None,
        email=_text(user.email) or None,
        additional_contact=_text(user.additional_contact) or None,
        telegram_username=_text(user.telegram_username) or None,
    )
    if not any((contact.name, contact.username, contact.role, contact.email, contact.additional_contact,
                contact.telegram_username)):
        return None
    return contact


def _apply_manual_node(node: LinkNode, title: str, contact: LinkContact | None, env: str = None):
    text = _text(title)
    if text and _title_is_placeholder(node):
        node.title = text
    if text and not _text(node.description):
        node.description = text
    if contact and not _text(node.author):
        node.author = contact.name or contact.username
        node.contact = contact
    if _text(env) and not _text(node.env):
        node.env = _text(env)


class ServiceLinksUseCase(Protocol):

    def build(self, _arg=None) -> ServiceLinks:
        ...


@bean
class ServiceLinksUseCaseImpl(ServiceLinksUseCase):
    list_deploys_uc: ListDeploysUseCase
    db: DB
    paas: PaaS
    settings: HealthcheckSettings

    def build(self, _arg=None) -> ServiceLinks:
        env = None
        rules = self.settings.snapshot()
        if rules["ignore_dev_deploys"] and rules["ignore_dev_machines"]:
            env = "prod"
        # Vertex IP and port are the machine and deploy port reported by the agent when scanning machines.
        listing = self.list_deploys_uc.find(filter=Deploy(env=env), with_machines=False, with_healthcheck=True,
                                            with_syslog_problems=False)
        links = build_service_links(listing.deploys or [])
        self._fill_catalog(links)
        self._fill_manual_nodes(links)
        return links

    def _fill_catalog(self, links: ServiceLinks):
        try:
            services = self.paas.list_services() or []
        except BaseException:
            return
        by_name: dict[str, tuple] = {}
        for service in services:
            title = _text(getattr(service, "title", None))
            description = _text(getattr(service, "description", None))
            if not title and not description:
                continue
            for raw in (getattr(service, "name", None), getattr(service, "deploy_name", None)):
                key = _text(raw).lower()
                if key:
                    by_name[key] = (title, description)
        for node in links.nodes:
            key = _text(node.service_name).lower()
            if not key or key not in by_name:
                continue
            title, description = by_name[key]
            if title:
                node.title = title
            if description and not _text(node.description):
                node.description = description

    def _load_manual_nodes(self):
        try:
            cursor = self.db.get().execute_sql("select place, author, title, env from public.nodes")
            return cursor.fetchall()
        except BaseException:
            return []

    def _user(self, user_id: int) -> LinkContact | None:
        try:
            return _contact_from_user(self.paas.get_user(int(user_id)))
        except BaseException:
            return None

    def _fill_manual_nodes(self, links: ServiceLinks):
        rows = self._load_manual_nodes()
        if not rows:
            return
        by_place: dict[str, tuple] = {}
        for place, author_id, title, env in rows:
            for key in _place_keys(place):
                by_place[key] = (author_id, title, env)
        pending = []
        author_ids = set()
        for node in links.nodes:
            row = None
            for key in _place_keys(node.id) | _place_keys(node.address) | _place_keys(node.title):
                row = by_place.get(key)
                if row:
                    break
            if not row:
                continue
            author_id, title, env = row
            needs_title = bool(_text(title)) and (_title_is_placeholder(node) or not _text(node.description))
            needs_author = bool(author_id) and not _text(node.author)
            needs_env = bool(_text(env)) and not _text(node.env)
            if not needs_title and not needs_author and not needs_env:
                continue
            pending.append((
                node,
                author_id if needs_author else None,
                title if needs_title else None,
                env if needs_env else None,
            ))
            if needs_author:
                author_ids.add(int(author_id))
        contacts = {user_id: self._user(user_id) for user_id in author_ids}
        for node, author_id, title, env in pending:
            _apply_manual_node(node, title, contacts.get(author_id) if author_id else None, env)
