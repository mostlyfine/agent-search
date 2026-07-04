import pytest
from pydantic import BaseModel

from shared.parsing import ResponseParseError, extract_json_block, parse_json_list


class Item(BaseModel):
    name: str


def test_extract_json_block_returns_fenced_content():
    text = "some text\n```json\n{\"a\": 1}\n```\nmore text"
    assert extract_json_block(text) == '{"a": 1}'


def test_extract_json_block_raises_when_missing():
    with pytest.raises(ResponseParseError):
        extract_json_block("no json block here")


def test_parse_json_list_validates_items():
    text = '```json\n[{"name": "a"}, {"name": "b"}]\n```'
    items = parse_json_list(text, Item)
    assert items == [Item(name="a"), Item(name="b")]


def test_parse_json_list_raises_on_invalid_json():
    with pytest.raises(ResponseParseError):
        parse_json_list("```json\nnot json\n```", Item)


def test_parse_json_list_raises_when_not_a_list():
    with pytest.raises(ResponseParseError):
        parse_json_list('```json\n{"name": "a"}\n```', Item)


def test_parse_json_list_raises_on_schema_mismatch():
    with pytest.raises(ResponseParseError):
        parse_json_list('```json\n[{"wrong_field": "a"}]\n```', Item)
