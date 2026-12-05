import pytest

from src.allgreen.adminapi.backend.usecase.system_settings import category_code


@pytest.mark.unit
def test_topic_title_must_equal_the_category_code():
    categories = [("kg", "Kyrgyzstan"), ("ru", "Russia"), (None, "Labs")]
    assert category_code("kg", categories) == "kg"
    assert category_code("  kg  ", categories) == "kg"
    assert category_code("Labs", categories) == "Labs"
    assert category_code("Kyrgyzstan", categories) is None
    assert category_code("k", categories) is None
    assert category_code("kg-west", categories) is None
    assert category_code("KG", categories) is None
    assert category_code("", categories) is None


@pytest.mark.unit
def test_machine_category_string_is_a_valid_topic_code():
    # Control panel uses machine.category; a topic titled exactly that binds.
    categories = [("ex", "Example"), ("kg", "kg")]
    assert category_code("kg", categories) == "kg"
    assert category_code("ex", categories) == "ex"
