import pytest
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.adminapi.backend.usecase.service_info_rules import MODE_HARD, MODE_SOFT, clean_info, \
    contact_key, is_blank, link_key, merge_items, parse_mode, scalar_updates, strict_items, contact_item, \
    workgroup_key
from src.allgreen.adminapi.backend.usecase.service_info_sync import rows_for_empty_team

CARD = {
    "title": "example",
    "description": "",
    "repo_url": "deploy://example",
    "longread": None,
    "tags": [],
}
INFO = {
    "title": "Example",
    "description": "A small service",
    "repo_url": "https://git.example.com/example.git",
    "longread": "# Example",
    "tags": ["example", "python"],
}


@pytest.mark.unit
def test_only_none_blank_text_and_empty_lists_are_empty():
    assert is_blank(None) and is_blank("") and is_blank("  ") and is_blank([]) and is_blank(["", " "])
    assert not is_blank("example")
    assert not is_blank("deploy://example")
    assert not is_blank(["a"])


@pytest.mark.unit
def test_soft_fills_empty_fields_and_keeps_a_title_equal_to_the_name_and_a_deploy_repo():
    updates = scalar_updates(CARD, INFO, MODE_SOFT)
    assert updates == {
        "description": "A small service",
        "longread": "# Example",
        "tags": ["example", "python"],
    }


@pytest.mark.unit
def test_soft_does_not_touch_filled_fields():
    card = dict(INFO, description="Kept", tags=["kept"])
    assert scalar_updates(card, dict(INFO, description="New", tags=["new"]), MODE_SOFT) == {}


@pytest.mark.unit
def test_hard_overwrites_filled_fields_but_a_blank_value_keeps_the_card():
    card = dict(CARD, description="Old description")
    info = dict(INFO, description="", repo_url=None)
    updates = scalar_updates(card, info, MODE_HARD)
    assert updates == {"title": "Example", "longread": "# Example", "tags": ["example", "python"]}


@pytest.mark.unit
def test_an_unchanged_value_is_not_written():
    assert scalar_updates(INFO, INFO, MODE_HARD) == {}


@pytest.mark.unit
def test_soft_adds_new_links_and_keeps_card_links_missing_from_the_file():
    card = [{"title": "Docs", "url": "https://a"}, {"title": "Chat", "url": "https://b"}]
    file = [{"title": "docs", "url": "https://a"}, {"title": "Site", "url": "https://c"}]
    merged = merge_items(card, file, link_key, MODE_SOFT)
    assert merged == [card[0], card[1], {"title": "Site", "url": "https://c"}]


@pytest.mark.unit
def test_soft_does_not_overwrite_a_matching_contact():
    card = [{"name": "Ilyas", "description": "Old note", "telegram": "iuzenov"}]
    file = [{"name": "Ilyas", "description": "New note", "telegram": "iuzenov"},
            {"name": "Ilyas", "description": "Other handle", "telegram": "other"}]
    merged = merge_items(card, file, contact_key, MODE_SOFT)
    assert merged[0]["description"] == "Old note"
    assert [item["telegram"] for item in merged] == ["iuzenov", "other"]


@pytest.mark.unit
def test_contact_identity_ignores_at_and_case():
    assert contact_key({"name": "Ilyas", "telegram": "@IUzenov"}) == contact_key({"name": "ilyas", "telegram": "iuzenov"})


@pytest.mark.unit
def test_hard_replaces_the_list_with_the_file():
    card = [{"title": "Old chat", "telegram": "x"}]
    file = [{"title": "Team", "telegram": "Team chat"}, {"title": "team", "telegram": "dup"}]
    assert merge_items(card, file, workgroup_key, MODE_HARD) == [{"title": "Team", "telegram": "Team chat"}]
    assert merge_items(card, [], workgroup_key, MODE_HARD) == []


@pytest.mark.unit
def test_clean_info_drops_unusable_items_and_keeps_the_rest():
    info = clean_info({
        "title": "  Интеграция с Arsenal ",
        "tags": ["полис", "two words", "страховые", "полис"],
        "links": [{"title": "Site", "url": "https://arsins.kg/ru"}, {"title": "Bad", "url": "ftp://x"}, {"url": "https://x"}],
        "contacts": [{"name": "Ильяс Узенов", "telegram": "@iuzenov"}, {"telegram": "nobody"}],
        "workgroups": [{"title": "Арсеналъ & М Булак", "telegram": "Арсеналъ & М Булак"}, {"telegram": "x"}],
        "repo_url": "",
    })
    assert info["title"] == "Интеграция с Arsenal"
    assert info["tags"] == ["полис", "страховые"]
    assert info["links"] == [{"title": "Site", "url": "https://arsins.kg/ru"}]
    assert info["contacts"] == [{"name": "Ильяс Узенов", "description": None, "telegram": "iuzenov"}]
    assert info["workgroups"] == [{"title": "Арсеналъ & М Булак", "telegram": "Арсеналъ & М Булак"}]
    assert info["repo_url"] is None
    assert clean_info(None)["links"] == []


@pytest.mark.unit
def test_an_editor_save_rejects_a_contact_without_a_name():
    with pytest.raises(CoreException):
        strict_items([{"telegram": "x"}], contact_item, contact_key, "Contacts")


@pytest.mark.unit
@pytest.mark.parametrize("value", ["", "merge", None])
def test_mode_is_soft_or_hard(value):
    with pytest.raises(CoreException):
        parse_mode(value)
    assert parse_mode(" Hard ") == MODE_HARD


@pytest.mark.unit
def test_an_empty_service_team_copies_every_machine_member_and_role():
    machine = [
        {"user_id": 2, "user_role": "admin"},
        {"user_id": 41, "user_role": "developer"},
        {"user_id": 41, "user_role": "developer"},
        {"user_id": 0, "user_role": "admin"},
        {"user_id": 9, "user_role": "  "},
    ]
    assert rows_for_empty_team(False, machine) == [(2, "admin"), (41, "developer")]
    assert rows_for_empty_team(True, machine) == []
