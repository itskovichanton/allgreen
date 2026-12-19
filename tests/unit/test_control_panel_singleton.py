import asyncio
import threading
from types import SimpleNamespace

import pytest

from src.allgreen.adminapi.backend.usecase.system_settings import _panel_map
from src.allgreen.alerts.backend.usecase.deploy_control_panel import DeployControlPanel


class _FakeTg:
    def __init__(self, chat_id=-1001, threads=None, panels=None):
        self._chat_id = chat_id
        self._threads = dict(threads or {})
        self._panels = dict(panels or {})
        self._stored: dict[str, tuple[int, int]] = {}
        self._next_id = 100
        self.sent_new = []
        self.edited = []
        self.pinned = []
        self.unpinned = []
        self.deleted = []

    def work_chat_id(self):
        return self._chat_id

    def work_threads(self):
        return dict(self._threads)

    def panel_message_id(self, category: str):
        return self._panels.get(category)

    def remember_panel_message(self, category: str, message_id: int):
        self._panels[category] = int(message_id)

    def stored_message(self, key: str):
        return self._stored.get(key)

    def seed_message(self, key: str, msg_id: int, thread_id: int, chat_id=None, ttl_sec=30e6):
        self._stored[key] = (int(msg_id), int(thread_id))

    def register_callback_data(self, **kwargs) -> str:
        return "cb"

    async def send_msg(self, text: str, reply_markup=None, thread=None, is_error=False, key=None,
                       ttl_sec=None, dedupe: bool = True):
        # Yield to let concurrent callers race if locking is missing.
        await asyncio.sleep(0.02)
        if key and key in self._stored:
            msg_id, _ = self._stored[key]
            self.edited.append((key, msg_id, thread))
            self._stored[key] = (msg_id, thread)
            return SimpleNamespace(message_id=msg_id, message_thread_id=thread)
        self._next_id += 1
        msg_id = self._next_id
        self.sent_new.append((key, msg_id, thread))
        if key:
            self._stored[key] = (msg_id, thread)
        return SimpleNamespace(message_id=msg_id, message_thread_id=thread)

    async def pin_message(self, message_id: int, chat_id=None) -> bool:
        self.pinned.append(message_id)
        return True

    async def unpin_message(self, message_id: int, chat_id=None) -> bool:
        self.unpinned.append(message_id)
        return True

    async def delete_msg(self, msg_id, thread=None, key=None, chat_id=None) -> bool:
        self.deleted.append((msg_id, thread, key))
        if key:
            self._stored.pop(key, None)
        return True

    async def send_error(self, ex, category=None):
        raise ex


class _FakePaas:
    def find_deploys(self, query, with_machines=False):
        return SimpleNamespace(deploys=[])


class _FakeAdmin:
    def __init__(self):
        self.saved = []

    def save_panel_message(self, chat_id, category, thread_id, message_id):
        self.saved.append((chat_id, category, thread_id, message_id))
        return {"ok": True}


def _make_panel(tg: _FakeTg, admin: _FakeAdmin) -> DeployControlPanel:
    panel = DeployControlPanel.__new__(DeployControlPanel)
    panel.tg = tg
    panel.paas = _FakePaas()
    panel.admin = admin
    panel._current_actions = {}
    panel._locks_guard = threading.Lock()
    panel._category_locks = {}
    panel._pinned_ids = {}
    return panel


@pytest.mark.unit
def test_panel_map_reads_valid_panel_ids():
    topics = {
        "kg": {"thread_id": 10, "title": "kg", "panel_message_id": 777},
        "ru": {"thread_id": 20, "title": "ru"},
        "bad": {"thread_id": 30, "panel_message_id": "nope"},
    }
    assert _panel_map(topics) == {"kg": 777}


@pytest.mark.unit
def test_concurrent_refreshes_post_only_one_pinned_panel():
    tg = _FakeTg(threads={"kg": 10})
    admin = _FakeAdmin()
    panel = _make_panel(tg, admin)

    async def run():
        await asyncio.gather(
            panel._update_for_category("kg"),
            panel._update_for_category("kg"),
            panel._update_for_category("kg"),
        )

    asyncio.run(run())
    assert len(tg.sent_new) == 1
    assert len(tg.edited) == 2
    assert tg.pinned == [101]
    assert admin.saved == [(-1001, "kg", 10, 101)]


@pytest.mark.unit
def test_redis_loss_reuses_persisted_panel_message_instead_of_duplicating():
    tg = _FakeTg(threads={"ru": 20}, panels={"ru": 555})
    admin = _FakeAdmin()
    panel = _make_panel(tg, admin)

    asyncio.run(panel._update_for_category("ru"))
    assert tg.sent_new == []
    assert tg.edited == [("control-panel:ru", 555, 20)]
    assert tg.pinned == [555]
    assert admin.saved == []


@pytest.mark.unit
def test_rebound_topic_unpins_and_deletes_old_panel_before_posting_new():
    tg = _FakeTg(threads={"kg": 99}, panels={"kg": 555})
    tg._stored["control-panel:kg"] = (555, 10)
    admin = _FakeAdmin()
    panel = _make_panel(tg, admin)

    asyncio.run(panel._update_for_category("kg"))
    assert tg.unpinned == [555]
    assert tg.deleted == [(555, 10, "control-panel:kg")]
    assert len(tg.sent_new) == 1
    assert tg.pinned == [101]
    assert admin.saved == [(-1001, "kg", 99, 101)]
