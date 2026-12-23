"""Edge cases of the report format and section choices next to test_daily_report.py."""

import pytest
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.adminapi.backend.usecase.daily_report_content import (
    DEFAULT_FORMATS,
    FORMATS,
    SECTIONS,
    format_send_time,
    parse_formats,
    parse_sections,
    parse_send_time,
    stored_formats,
    stored_sections,
)


@pytest.mark.unit
def test_defaults_are_pdf_and_every_section():
    assert DEFAULT_FORMATS == ("pdf",)
    assert FORMATS == ("pdf", "html")
    assert stored_formats(None) == ["pdf"]
    assert stored_sections(None) == list(SECTIONS)


@pytest.mark.unit
def test_stored_values_drop_unknown_items_and_keep_known_ones():
    assert stored_formats('["pdf", "doc"]') == ["pdf"]
    assert stored_formats('[" HTML "]') == ["html"]
    assert stored_sections('["health", "charts"]') == ["health"]
    assert stored_sections('["BY_SERVICE", "by_service"]') == ["by_service"]


@pytest.mark.unit
@pytest.mark.parametrize("text", ["null", "42", '"pdf"', "[", '{"formats": ["html"]}', "[null]"])
def test_broken_stored_values_fall_back_to_defaults(text):
    assert stored_formats(text) == ["pdf"]
    assert stored_sections(text) == list(SECTIONS)


@pytest.mark.unit
def test_save_keeps_canonical_order_and_ignores_case_and_spaces():
    assert parse_formats([" html", "PDF "]) == ["pdf", "html"]
    assert parse_sections(["health", "Checklists", "by_service", "checklist_problems"]) == list(SECTIONS)


@pytest.mark.unit
@pytest.mark.parametrize("raw", [["pdf", "doc"], ["html", ""], ("pdf",), {"pdf": True}])
def test_save_rejects_an_unknown_format_even_next_to_a_known_one(raw):
    with pytest.raises(CoreException):
        parse_formats(raw)


@pytest.mark.unit
@pytest.mark.parametrize("raw", [["health", "charts"], ["checklists", " "], ("health",)])
def test_save_rejects_an_unknown_section_even_next_to_a_known_one(raw):
    with pytest.raises(CoreException):
        parse_sections(raw)


@pytest.mark.unit
def test_rejections_name_the_problem():
    with pytest.raises(CoreException) as empty:
        parse_formats([])
    assert "at least one report format" in empty.value.message
    with pytest.raises(CoreException) as unknown:
        parse_sections(["charts"])
    assert "charts" in unknown.value.message


@pytest.mark.unit
@pytest.mark.parametrize("value", ["   ", 0, False])
def test_blank_send_time_means_not_scheduled(value):
    assert parse_send_time(value) is None


@pytest.mark.unit
def test_send_time_round_trips_through_its_text_form():
    for text in ("00:00", "06:05", "23:59"):
        assert format_send_time(parse_send_time(text)) == text
    assert format_send_time(None) == ""
