"""serviceapi file copy rules and the /allgreen endpoints of the SDK. No network, no S3."""

import hashlib
import sys
import types
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.allgreen.apis.common.info.frontend.support import AllgreenInfoFastAPISupport, build_info, safe_relative
from src.allgreen.object_storage import StoredObject

from src.allgreen.serviceapi.backend.entity.common import Deploy


def _import_service_materials():
    metrics = "src.mybootstrap_core_itskovichanton.metrics_export"
    if metrics in sys.modules:
        from src.allgreen.serviceapi.backend.usecase import service_materials
        return service_materials
    stub = types.ModuleType(metrics)
    stub.MetricsExporter = type("MetricsExporter", (), {})
    stub.prometheus_metric = lambda *args, **kwargs: (lambda fn: fn)
    sys.modules[metrics] = stub
    try:
        from src.allgreen.serviceapi.backend.usecase import service_materials
        return service_materials
    finally:
        if sys.modules.get(metrics) is stub:
            del sys.modules[metrics]


_materials = _import_service_materials()
MODE_HARD = _materials.MODE_HARD
MODE_SOFT = _materials.MODE_SOFT
ServiceInfoSyncImpl = _materials.ServiceInfoSyncImpl
encode_title = _materials.encode_title
needs_copy = _materials.needs_copy
pick_deploys = _materials.pick_deploys
remote_entries = _materials.remote_entries
stale_keys = _materials.stale_keys
is_prod_deploy = _materials.is_prod_deploy
machine_ip = _materials.machine_ip

SHA = "a" * 64


@pytest.mark.unit
def test_a_stored_copy_with_the_same_sha256_and_title_is_not_downloaded():
    stored = StoredObject(key="k", size=1, metadata={"sha256": SHA, "title": encode_title("Документация")})
    assert not needs_copy(stored, SHA, "Документация")
    assert needs_copy(stored, "b" * 64, "Документация")
    assert needs_copy(stored, SHA, "Other title")
    assert needs_copy(None, SHA, None)
    assert needs_copy(stored, None, None)


@pytest.mark.unit
def test_remote_entries_reject_escaping_paths():
    entries = remote_entries({"files": [
        {"name": "materials/a.pdf", "sha256": SHA.upper(), "title": " A "},
        {"name": "../secret"},
        {"name": "/etc/passwd"},
        {"name": "materials/a.pdf"},
        {"name": "b.txt", "sha256": "short"},
    ]})
    assert entries == [("materials/a.pdf", SHA, "A"), ("b.txt", None, None)]
    assert remote_entries({"nope": []}) is None


@pytest.mark.unit
def test_stale_keys_are_the_stored_keys_the_service_no_longer_lists():
    stored = [StoredObject(key=key, size=0, metadata={}) for key in ("p/a", "p/b", "p/dir/")]
    assert stale_keys(stored, {"p/a"}) == ["p/b"]


@pytest.mark.unit
def test_prod_walk_keeps_a_deploy_with_no_environment():
    assert is_prod_deploy(Deploy(name="arsenal", env="prod"))
    assert is_prod_deploy(Deploy(name="arsenal", env=""))
    assert not is_prod_deploy(Deploy(name="helper", env="dev"))
    assert machine_ip(Deploy(name="arsenal", machine="192.168.200.56")) == "192.168.200.56"


@pytest.mark.unit
def test_the_walk_fills_an_empty_team_even_when_the_card_was_already_synced():
    from src.allgreen.serviceapi.backend.entity.common import Machine

    pulled = []
    filled = []

    class _Listing:
        deploys = [
            Deploy(name="arsenal", env="prod", internal_url="http://192.168.200.56:5083",
                   port_status="LISTEN", machine=Machine(ip="192.168.200.56")),
            Deploy(name="helper", env="dev", internal_url="http://10.0.0.2:1",
                   port_status="LISTEN", machine=Machine(ip="10.0.0.2")),
        ]

    sync = ServiceInfoSyncImpl.__new__(ServiceInfoSyncImpl)
    sync._lock = __import__("threading").Lock()
    sync._logger = SimpleNamespace(info=lambda *args, **kwargs: None)
    sync.list_deploys_uc = SimpleNamespace(find=lambda **kwargs: _Listing())
    sync.paas = SimpleNamespace(
        service_sync_state=lambda name: {"exists": True, "info_synced_at": "2026-12-26T00:00:00+00:00"},
        fill_empty_service_team=lambda name, ip: filled.append((name, ip)) or {"copied": 2},
    )
    sync._pull = lambda name, deploy, mode: pulled.append(name)

    sync._walk()
    assert pulled == []
    assert filled == [("arsenal", "192.168.200.56")]


@pytest.mark.unit
def test_one_deploy_per_name_prefers_a_listening_one():
    down = Deploy(name="svc", internal_url="http://10.0.0.1:1", port_status="CLOSED")
    up = Deploy(name="svc", internal_url="http://10.0.0.2:1", port_status="LISTEN")
    no_url = Deploy(name="other", internal_url="<none>")
    chosen = pick_deploys([down, up, no_url])
    assert list(chosen) == ["svc"] and chosen["svc"] is up


class _Response:
    def __init__(self, status: int, payload=None, content: bytes = b""):
        self.status_code = status
        self._payload = payload
        self.content = content

    def json(self):
        if self._payload is None:
            raise ValueError("not json")
        return self._payload


class _Session:
    def __init__(self, routes: dict):
        self.routes = routes
        self.calls: list[str] = []

    def get(self, url, timeout=None):
        self.calls.append(url)
        return self.routes.get(url) or _Response(404)


class _Storage:
    def __init__(self, objects: dict):
        self.objects = objects

    def head(self, key):
        found = self.objects.get(key)
        return StoredObject(key=key, size=len(found[0]), metadata=found[1]) if found else None

    def put(self, key, data, content_type, metadata=None):
        self.objects[key] = (data, dict(metadata or {}))

    def list(self, prefix):
        return [StoredObject(key=key, size=0, metadata={}) for key in self.objects if key.startswith(prefix)]

    def delete(self, key):
        self.objects.pop(key, None)


def _sync(session, storage) -> ServiceInfoSyncImpl:
    sync = ServiceInfoSyncImpl.__new__(ServiceInfoSyncImpl)
    sync._session = session
    sync.storage = storage
    sync._logger = SimpleNamespace(info=lambda *args, **kwargs: None)
    return sync


def _service():
    new = b"new bytes"
    session = _Session({
        "http://svc/allgreen/files": _Response(200, {"files": [
            {"name": "a.txt", "sha256": SHA, "title": "A"},
            {"name": "b.txt", "sha256": hashlib.sha256(new).hexdigest()},
        ]}),
        "http://svc/allgreen/files/b.txt": _Response(200, content=new),
    })
    storage = _Storage({
        "service-files/svc/a.txt": (b"same", {"sha256": SHA, "title": "A"}),
        "service-files/svc/old.txt": (b"old", {}),
    })
    return session, storage


@pytest.mark.unit
def test_soft_copy_skips_unchanged_files_and_keeps_extra_stored_files():
    session, storage = _service()
    summary = _sync(session, storage)._copy_files("svc", "http://svc", MODE_SOFT)
    assert summary == {"listed": True, "copied": 1, "unchanged": 1, "failed": 0, "removed": 0}
    assert "http://svc/allgreen/files/a.txt" not in session.calls
    assert storage.objects["service-files/svc/b.txt"][0] == b"new bytes"
    assert "service-files/svc/old.txt" in storage.objects


@pytest.mark.unit
def test_hard_copy_mirrors_and_removes_files_the_service_no_longer_publishes():
    session, storage = _service()
    summary = _sync(session, storage)._copy_files("svc", "http://svc", MODE_HARD)
    assert summary["removed"] == 1
    assert sorted(storage.objects) == ["service-files/svc/a.txt", "service-files/svc/b.txt"]


@pytest.mark.unit
def test_an_old_service_falls_back_to_paas_files_and_nothing_is_deleted_without_a_listing():
    session = _Session({
        "http://old/paas/files": _Response(200, {"files": [{"name": "overview.txt", "sha256": SHA}]}),
        "http://old/paas/files/overview.txt": _Response(200, content=b"x"),
    })
    storage = _Storage({})
    summary = _sync(session, storage)._copy_files("old", "http://old", MODE_SOFT)
    assert summary["copied"] == 1 and "service-files/old/overview.txt" in storage.objects

    storage = _Storage({"service-files/none/kept.txt": (b"x", {})})
    summary = _sync(_Session({}), storage)._copy_files("none", "http://none", MODE_HARD)
    assert summary["listed"] is False and "service-files/none/kept.txt" in storage.objects


@pytest.mark.unit
@pytest.mark.parametrize("value", ["../x", "/etc/passwd", "a/../b", "a//b", "C:/x", "a\nb", "", None])
def test_safe_relative_rejects_escapes(value):
    assert safe_relative(value) is None


@pytest.mark.unit
def test_longread_is_a_file_or_inline_markdown(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "README.md").write_text("# From file\n", encoding="utf-8")
    assert build_info({"longread": "README.md"})["longread"] == "# From file"
    assert build_info({"longread": "# Title\n\nBody"})["longread"] == "# Title\n\nBody"
    assert build_info({"longread": "../README.md"})["longread"] == "../README.md"
    assert build_info({"longread": "MISSING.md"})["longread"] is None
    assert build_info({"title": "  ", "tags": "a, b"}) == {
        "title": None, "description": None, "tags": ["a", "b"], "repo_url": None, "longread": None,
        "files": [], "links": [], "contacts": [], "workgroups": [],
    }


def _client() -> TestClient:
    app = FastAPI()
    AllgreenInfoFastAPISupport().mount(app)
    return TestClient(app)


@pytest.mark.unit
def test_allgreen_endpoints_serve_only_declared_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    client = _client()
    assert client.get("/allgreen/info").status_code == 404
    (tmp_path / "allgreen").mkdir()
    (tmp_path / "materials").mkdir()
    (tmp_path / "materials" / "doc.pdf").write_bytes(b"pdf")
    (tmp_path / "secret.txt").write_text("no", encoding="utf-8")
    (tmp_path / "allgreen" / "info.yml").write_text(
        "title: Svc\nfiles:\n  - title: Doc\n    path: materials/doc.pdf\n  - path: ../outside\n",
        encoding="utf-8",
    )
    info = client.get("/allgreen/info").json()
    assert info["title"] == "Svc" and info["files"] == [{"title": "Doc", "path": "materials/doc.pdf"}]
    listed = client.get("/allgreen/files").json()["files"]
    assert listed == [{"name": "materials/doc.pdf", "size": 3, "sha256": hashlib.sha256(b"pdf").hexdigest(),
                       "title": "Doc"}]
    assert client.get("/allgreen/files/materials/doc.pdf").content == b"pdf"
    assert client.get("/allgreen/files/secret.txt").status_code == 404
    assert client.get("/allgreen/files/..%2Fsecret.txt").status_code == 404


@pytest.mark.unit
def test_allgreen_files_fall_back_to_materials_paas(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "materials" / "paas" / "notes").mkdir(parents=True)
    (tmp_path / "materials" / "paas" / "notes" / "counter.txt").write_text("1", encoding="utf-8")
    client = _client()
    names = [row["name"] for row in client.get("/allgreen/files").json()["files"]]
    assert names == ["notes/counter.txt"]
    assert client.get("/allgreen/files/notes/counter.txt").text == "1"
