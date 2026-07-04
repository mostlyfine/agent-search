import pytest

from shared.instructions import load_instruction


def test_returns_default_when_path_is_none():
    assert load_instruction("default text", None) == "default text"


def test_returns_file_contents_when_path_given(tmp_path):
    instruction_file = tmp_path / "custom.md"
    instruction_file.write_text("custom instruction", encoding="utf-8")
    assert load_instruction("default text", str(instruction_file)) == "custom instruction"


def test_raises_when_path_does_not_exist(tmp_path):
    missing = tmp_path / "missing.md"
    with pytest.raises(FileNotFoundError):
        load_instruction("default text", str(missing))
