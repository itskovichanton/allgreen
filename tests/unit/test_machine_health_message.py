import pytest

from src.allgreen.adminapi.backend.usecase.system_settings import _sticky_key
from src.allgreen.alerts.backend.usecase.telegrambot import _prepare_text, _sticky_alert_key


@pytest.mark.unit
def test_only_machine_health_keys_are_sticky():
    assert _sticky_key("machine-healthcheck:10.1.2.49") == "machine-healthcheck:10.1.2.49"
    assert _sticky_alert_key("machine-healthcheck:10.1.2.49")
    assert _sticky_key("deploy-healthcheck:10.1.2.49") == ""
    assert _sticky_key("control-panel:kg") == ""
    assert not _sticky_alert_key("")


@pytest.mark.unit
def test_sticky_status_text_has_no_countdown_footer():
    sticky = _prepare_text("Machine 10.1.2.49 healthcheck reported poor health", ttl_sec=30 * 24 * 3600)
    short = _prepare_text("temporary notice", ttl_sec=60)
    assert "disappears in" not in sticky
    assert "disappears in" in short
