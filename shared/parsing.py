from __future__ import annotations

import json
import re
from typing import TypeVar

from google.genai import types
from pydantic import BaseModel, ValidationError

_JSON_BLOCK_RE = re.compile(r"```json\s*(.*?)\s*```", re.DOTALL)

T = TypeVar("T", bound=BaseModel)


class ResponseParseError(Exception):
    pass


def extract_text(content: types.Content | None) -> str:
    if not content or not content.parts:
        return ""
    return "".join(part.text or "" for part in content.parts)


def extract_json_block(text: str) -> str:
    match = _JSON_BLOCK_RE.search(text)
    if match is None:
        raise ResponseParseError("no ```json code block found in response")
    return match.group(1)


def parse_json_list(text: str, item_model: type[T]) -> list[T]:
    raw = extract_json_block(text)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ResponseParseError(f"invalid JSON: {exc}") from exc
    if not isinstance(data, list):
        raise ResponseParseError("expected a JSON array")
    try:
        return [item_model.model_validate(item) for item in data]
    except ValidationError as exc:
        raise ResponseParseError(f"schema validation failed: {exc}") from exc
