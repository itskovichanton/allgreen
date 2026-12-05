import pytest
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.adminapi.backend.usecase.manage_machines import _port
from src.allgreen.adminapi.backend.usecase.manage_users import _image_type, _telegram_name


@pytest.mark.unit
def test_agent_port_defaults_and_accepts_a_number():
    assert _port("") == 4001
    assert _port(None) == 4001
    assert _port(" 8090 ") == 8090


@pytest.mark.unit
@pytest.mark.parametrize("value", ["zero", "0", "70000"])
def test_agent_port_rejects_bad_values(value):
    with pytest.raises(CoreException):
        _port(value)


@pytest.mark.unit
def test_telegram_name_drops_at_and_case():
    assert _telegram_name(" @Example.User ") == "example.user"


@pytest.mark.unit
def test_avatar_accepts_png_and_rejects_other_bytes():
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8
    assert _image_type(png) == "image/png"
    with pytest.raises(CoreException):
        _image_type(b"not an image")
    with pytest.raises(CoreException):
        _image_type(b"")
