import pytest

from src.allgreen.serviceapi.backend.entity.common import Deploy, HealthcheckResult
from src.allgreen.serviceapi.backend.usecase.sentry import SentryProcessorUseCase, _Config


@pytest.mark.unit
def test_empty_glitchtip_host_skips_project_setup():
    uc = object.__new__(SentryProcessorUseCase)
    uc.cfg = _Config(host="")
    called = {"ensure": False}

    def boom(service_name):
        called["ensure"] = True
        raise AssertionError(f"must not contact GlitchTip for {service_name}")

    uc._ensure_glitchtip_project = boom
    result = HealthcheckResult()
    uc._on_healthcheck_completed_event_received(result, Deploy(name="example"))
    assert called["ensure"] is False
    assert result.sentry_project_id is None
    assert result.sentry_key is None


@pytest.mark.unit
def test_blank_glitchtip_host_skips_project_setup():
    uc = object.__new__(SentryProcessorUseCase)
    uc.cfg = _Config(host="   ")
    uc._ensure_glitchtip_project = lambda service_name: (_ for _ in ()).throw(
        AssertionError("must not contact GlitchTip")
    )
    uc._on_healthcheck_completed_event_received(HealthcheckResult(), Deploy(name="example"))
