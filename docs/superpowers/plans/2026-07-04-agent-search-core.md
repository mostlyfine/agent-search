# agent-search コア基盤 実装計画

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Google ADK 2.0を用いたinterface(Slack Bot)/agent teams/agent(GitHub, Slack)の3層検索システムのコア基盤を実装し、疎結合な拡張パターンを確立する。

**Architecture:** interfaceは常にA2A(HTTP)でagent teamsに接続する。agent teamsはLLMベースのルーター(router_agent)でどのagentに問い合わせるか決め、各agentをTOML設定の`mode`(in_process/a2a)に応じてローカル呼び出しまたはリモートA2A呼び出しし、成功分のみを集約したうえでLLM(summarizer_agent)が自然文要約を生成し、`AgentTeamResponse`として構造化データを返す。GitHub/Slack各agentはLLM+検索ツール(McpToolset / Slack SDK)を使い、応答末尾のJSONコードブロックとして結果を返す規約とする(ADKではtoolsとoutput_schemaの併用が信頼できないため)。

**Tech Stack:** Python 3.11+, `google-adk>=2.0,<3.0`, `slack-bolt`, `slack-sdk`, `pydantic>=2`, `uvicorn`, `uv`(パッケージ管理), `pytest`/`pytest-asyncio`。

## Global Constraints

- 依存: `google-adk>=2.0,<3.0`、Python `>=3.11`、パッケージ管理は`uv`
- リポジトリ構成: モノレポ(`interfaces/`, `agent_team/`, `agents/`, `shared/`, `config/`, `instructions/`, `tests/`)
- 設定は単一ファイル`config/config.toml`にまとめ、環境差分は`config__<section>__<key>`形式の環境変数でオーバーライドする
- 秘密情報はTOMLに直接書かず、`token_env`で環境変数名のみを指定する
- instruction上書きは`instruction_path`にテキストファイルパスを指定、省略時はコード内蔵のデフォルトinstructionを使う
- interface ⇔ agent teamsは常にA2A(HTTP)経由。agent teams ⇔ agentは`mode = "in_process"`(AgentTool/直接呼び出し)または`mode = "a2a"`(RemoteA2aAgent)のハイブリッド
- agent teamsのレスポンスは構造化データ`AgentTeamResponse(summary, results, errors)`
- 一部agentの失敗/タイムアウトは許容し、成功分のみ`results`に格納、失敗理由を`errors`に記録する(全体を失敗にしない)
- Slack上のセッションはスレッド単位(`{channel_id}:{thread_ts}`)で継続する
- セッションバックエンドは`in_memory`と`database`のみ実装する(GCS/S3は将来拡張、今回は対象外)
- テストは単体テスト(モック)中心。実API(GitHub/Slack/Gemini)を使う検証はCIに含めず、最終タスクで手動実行する

参照元スペック: `docs/superpowers/specs/2026-07-04-agent-search-core-design.md`

---

## Task 1: プロジェクトスキャフォールディング

**Files:**
- Create: `pyproject.toml`
- Create: `.gitignore`
- Create: `shared/__init__.py`, `agents/__init__.py`, `agents/github/__init__.py`, `agents/slack/__init__.py`, `agent_team/__init__.py`, `interfaces/__init__.py`, `interfaces/slack_bot/__init__.py`
- Create: `tests/__init__.py`, `tests/shared/__init__.py`, `tests/agents/__init__.py`, `tests/agents/github/__init__.py`, `tests/agents/slack/__init__.py`, `tests/agent_team/__init__.py`, `tests/interfaces/__init__.py`, `tests/interfaces/slack_bot/__init__.py`

**Interfaces:**
- Produces: `uv run pytest`が実行できるプロジェクト構造

- [ ] **Step 1: ディレクトリ構造とパッケージ初期化ファイルを作成**

```bash
mkdir -p shared agents/github agents/slack agent_team interfaces/slack_bot config instructions \
  tests/shared tests/agents/github tests/agents/slack tests/agent_team tests/interfaces/slack_bot
touch shared/__init__.py agents/__init__.py agents/github/__init__.py agents/slack/__init__.py \
  agent_team/__init__.py interfaces/__init__.py interfaces/slack_bot/__init__.py \
  tests/__init__.py tests/shared/__init__.py tests/agents/__init__.py tests/agents/github/__init__.py \
  tests/agents/slack/__init__.py tests/agent_team/__init__.py tests/interfaces/__init__.py \
  tests/interfaces/slack_bot/__init__.py
```

- [ ] **Step 2: `pyproject.toml`を作成**

```toml
[project]
name = "agent-search"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "google-adk>=2.0,<3.0",
    "slack-bolt>=1.20",
    "slack-sdk>=3.27",
    "pydantic>=2.6",
    "uvicorn>=0.30",
]

[dependency-groups]
dev = [
    "pytest>=8.0",
    "pytest-asyncio>=0.23",
]

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["shared", "agents", "agent_team", "interfaces"]
```

- [ ] **Step 3: `.gitignore`を作成**

```
.venv/
__pycache__/
*.pyc
.env
*.egg-info/
```

- [ ] **Step 4: 依存関係をインストールして検証**

Run: `uv sync`
Expected: 仮想環境が作成され、`google-adk`等の依存が解決されること(エラーなく終了)

- [ ] **Step 5: 空のテストスイートが実行できることを確認**

Run: `uv run pytest`
Expected: `no tests ran` もしくは `collected 0 items`(エラーなく終了)

- [ ] **Step 6: コミット**

```bash
git add pyproject.toml .gitignore shared agents agent_team interfaces tests
git commit -m "chore: scaffold agent-search monorepo structure"
```

---

## Task 2: 共有データ契約 `shared/schemas.py`

**Files:**
- Create: `shared/schemas.py`
- Test: `tests/shared/test_schemas.py`

**Interfaces:**
- Produces: `SearchResult(source: str = "", title: str, url: str, snippet: str)`, `AgentTeamResponse(summary: str, results: list[SearchResult], errors: list[str])` — 以降の全タスクがこの2モデルを使用する

- [ ] **Step 1: 失敗するテストを書く**

```python
# tests/shared/test_schemas.py
from shared.schemas import AgentTeamResponse, SearchResult


def test_search_result_defaults_source_to_empty_string():
    result = SearchResult(title="t", url="http://example.com", snippet="s")
    assert result.source == ""


def test_agent_team_response_round_trips_through_json():
    response = AgentTeamResponse(
        summary="done",
        results=[SearchResult(source="github", title="t", url="http://example.com", snippet="s")],
        errors=["slack: timeout"],
    )
    restored = AgentTeamResponse.model_validate_json(response.model_dump_json())
    assert restored == response
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `uv run pytest tests/shared/test_schemas.py -v`
Expected: FAIL(`ModuleNotFoundError: No module named 'shared.schemas'`)

- [ ] **Step 3: 実装**

```python
# shared/schemas.py
from pydantic import BaseModel


class SearchResult(BaseModel):
    # source は各agentのLLM出力には含めず、agent_teamが集約後に埋める
    source: str = ""
    title: str
    url: str
    snippet: str


class AgentTeamResponse(BaseModel):
    summary: str
    results: list[SearchResult]
    errors: list[str]
```

- [ ] **Step 4: テストが通ることを確認**

Run: `uv run pytest tests/shared/test_schemas.py -v`
Expected: PASS(2 passed)

- [ ] **Step 5: コミット**

```bash
git add shared/schemas.py tests/shared/test_schemas.py
git commit -m "feat: add SearchResult and AgentTeamResponse data contracts"
```

---

## Task 3: JSON抽出ユーティリティ `shared/parsing.py`

**Files:**
- Create: `shared/parsing.py`
- Test: `tests/shared/test_parsing.py`

**Interfaces:**
- Consumes: `SearchResult`(Task 2)
- Produces: `ResponseParseError(Exception)`, `extract_json_block(text: str) -> str`, `parse_json_list(text: str, item_model: type[BaseModel]) -> list[BaseModel]` — Task 7/8/11のagent/router出力パースで使用

- [ ] **Step 1: 失敗するテストを書く**

```python
# tests/shared/test_parsing.py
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
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `uv run pytest tests/shared/test_parsing.py -v`
Expected: FAIL(`ModuleNotFoundError: No module named 'shared.parsing'`)

- [ ] **Step 3: 実装**

```python
# shared/parsing.py
from __future__ import annotations

import json
import re
from typing import TypeVar

from pydantic import BaseModel, ValidationError

_JSON_BLOCK_RE = re.compile(r"```json\s*(.*?)\s*```", re.DOTALL)

T = TypeVar("T", bound=BaseModel)


class ResponseParseError(Exception):
    pass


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
```

- [ ] **Step 4: テストが通ることを確認**

Run: `uv run pytest tests/shared/test_parsing.py -v`
Expected: PASS(6 passed)

- [ ] **Step 5: コミット**

```bash
git add shared/parsing.py tests/shared/test_parsing.py
git commit -m "feat: add JSON code block extraction/parsing utility"
```

---

## Task 4: instruction上書きユーティリティ `shared/instructions.py`

**Files:**
- Create: `shared/instructions.py`
- Test: `tests/shared/test_instructions.py`

**Interfaces:**
- Produces: `load_instruction(default_text: str, instruction_path: str | None) -> str` — Task 7/8/11/12のagent構築で使用

- [ ] **Step 1: 失敗するテストを書く**

```python
# tests/shared/test_instructions.py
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
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `uv run pytest tests/shared/test_instructions.py -v`
Expected: FAIL(`ModuleNotFoundError: No module named 'shared.instructions'`)

- [ ] **Step 3: 実装**

```python
# shared/instructions.py
from pathlib import Path


def load_instruction(default_text: str, instruction_path: str | None) -> str:
    if instruction_path is None:
        return default_text
    path = Path(instruction_path)
    if not path.is_file():
        raise FileNotFoundError(f"instruction file not found: {instruction_path}")
    return path.read_text(encoding="utf-8")
```

- [ ] **Step 4: テストが通ることを確認**

Run: `uv run pytest tests/shared/test_instructions.py -v`
Expected: PASS(3 passed)

- [ ] **Step 5: コミット**

```bash
git add shared/instructions.py tests/shared/test_instructions.py
git commit -m "feat: add instruction override loader"
```

---

## Task 5: 設定ローダー `shared/config.py`

**Files:**
- Create: `shared/config.py`
- Test: `tests/shared/test_config.py`

**Interfaces:**
- Produces: `LlmConfig`, `SessionConfig`, `AgentTeamServerConfig`, `SlackBotInterfaceConfig`, `AgentConfig`, `AppConfig`, `load_config(path, env=None) -> AppConfig` — 以降の全エントリポイント(agents/*/main.py, agent_team/main.py, interfaces/slack_bot/main.py)で使用

- [ ] **Step 1: 失敗するテストを書く**

```python
# tests/shared/test_config.py
from shared.config import load_config

BASE_TOML = """
[llm]
model = "gemini-flash-latest"
use_vertex_ai = false

[session]
backend = "in_memory"

[agent_team]
host = "0.0.0.0"
port = 8000

[interfaces.slack_bot]
mode = "socket"
token_env = "SLACK_BOT_TOKEN"
agent_team_endpoint = "http://localhost:8000"

[agents.github]
mode = "in_process"
token_env = "GITHUB_TOKEN"
instruction_path = "instructions/github.md"

[agents.slack]
mode = "a2a"
host = "0.0.0.0"
port = 8001
endpoint = "http://slack-agent:8001"
token_env = "SLACK_USER_TOKEN"
"""


def test_load_config_parses_toml_sections(tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(BASE_TOML, encoding="utf-8")

    config = load_config(config_file, env={})

    assert config.llm.model == "gemini-flash-latest"
    assert config.session.backend == "in_memory"
    assert config.agent_team.port == 8000
    assert config.interfaces["slack_bot"].mode == "socket"
    assert config.agents["github"].mode == "in_process"
    assert config.agents["slack"].endpoint == "http://slack-agent:8001"


def test_env_override_replaces_scalar_value(tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(BASE_TOML, encoding="utf-8")

    config = load_config(
        config_file,
        env={"config__session__backend": "database"},
    )

    assert config.session.backend == "database"


def test_env_override_replaces_nested_agent_value(tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(BASE_TOML, encoding="utf-8")

    config = load_config(
        config_file,
        env={"config__agents__slack__endpoint": "http://localhost:8001"},
    )

    assert config.agents["slack"].endpoint == "http://localhost:8001"


def test_env_override_coerces_int_and_bool(tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(BASE_TOML, encoding="utf-8")

    config = load_config(
        config_file,
        env={
            "config__agent_team__port": "9000",
            "config__llm__use_vertex_ai": "true",
        },
    )

    assert config.agent_team.port == 9000
    assert config.llm.use_vertex_ai is True
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `uv run pytest tests/shared/test_config.py -v`
Expected: FAIL(`ModuleNotFoundError: No module named 'shared.config'`)

- [ ] **Step 3: 実装**

```python
# shared/config.py
from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any

from pydantic import BaseModel


class LlmConfig(BaseModel):
    model: str = "gemini-flash-latest"
    use_vertex_ai: bool = False


class SessionConfig(BaseModel):
    backend: str = "in_memory"
    db_url_env: str | None = None


class AgentTeamServerConfig(BaseModel):
    host: str = "0.0.0.0"
    port: int = 8000


class SlackBotInterfaceConfig(BaseModel):
    mode: str = "socket"
    token_env: str = "SLACK_BOT_TOKEN"
    agent_team_endpoint: str = "http://localhost:8000"


class AgentConfig(BaseModel):
    mode: str = "in_process"
    host: str = "0.0.0.0"
    port: int | None = None
    endpoint: str | None = None
    token_env: str | None = None
    instruction_path: str | None = None


class AppConfig(BaseModel):
    llm: LlmConfig = LlmConfig()
    session: SessionConfig = SessionConfig()
    agent_team: AgentTeamServerConfig = AgentTeamServerConfig()
    interfaces: dict[str, SlackBotInterfaceConfig] = {}
    agents: dict[str, AgentConfig] = {}


def _coerce_like(current: Any, value: str) -> Any:
    if isinstance(current, bool):
        return value.lower() in ("1", "true", "yes")
    if isinstance(current, int):
        return int(value)
    return value


def _set_nested(data: dict[str, Any], keys: list[str], value: str) -> None:
    cursor = data
    for key in keys[:-1]:
        cursor = cursor.setdefault(key, {})
    leaf = keys[-1]
    cursor[leaf] = _coerce_like(cursor.get(leaf), value)


def load_config(path: str | Path, env: dict[str, str] | None = None) -> AppConfig:
    env = dict(os.environ) if env is None else env
    with open(path, "rb") as f:
        data = tomllib.load(f)

    prefix = "config__"
    for key, value in env.items():
        if not key.startswith(prefix):
            continue
        parts = key[len(prefix):].lower().split("__")
        _set_nested(data, parts, value)

    return AppConfig.model_validate(data)
```

- [ ] **Step 4: テストが通ることを確認**

Run: `uv run pytest tests/shared/test_config.py -v`
Expected: PASS(4 passed)

- [ ] **Step 5: コミット**

```bash
git add shared/config.py tests/shared/test_config.py
git commit -m "feat: add TOML config loader with env var overrides"
```

---

## Task 6: デフォルト設定ファイルとinstructions

**Files:**
- Create: `config/config.toml`
- Create: `instructions/github.md`
- Create: `instructions/slack.md`
- Test: `tests/shared/test_default_config.py`

**Interfaces:**
- Consumes: `load_config`(Task 5)
- Produces: local実行時のデフォルト設定ファイル一式

- [ ] **Step 1: 失敗するテストを書く**

```python
# tests/shared/test_default_config.py
from pathlib import Path

from shared.config import load_config

CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "config.toml"


def test_default_config_file_loads_and_declares_both_agents():
    config = load_config(CONFIG_PATH, env={})

    assert set(config.agents.keys()) == {"github", "slack"}
    assert config.agents["github"].mode == "in_process"
    assert config.agents["slack"].mode == "a2a"
    assert "slack_bot" in config.interfaces
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `uv run pytest tests/shared/test_default_config.py -v`
Expected: FAIL(`FileNotFoundError`)

- [ ] **Step 3: `config/config.toml`を作成**

```toml
[llm]
model = "gemini-flash-latest"
use_vertex_ai = false

[session]
backend = "in_memory"

[agent_team]
host = "0.0.0.0"
port = 8000

[interfaces.slack_bot]
mode = "socket"
token_env = "SLACK_BOT_TOKEN"
agent_team_endpoint = "http://localhost:8000"

[agents.github]
mode = "in_process"
token_env = "GITHUB_TOKEN"
instruction_path = "instructions/github.md"

[agents.slack]
mode = "a2a"
host = "0.0.0.0"
port = 8001
endpoint = "http://slack-agent:8001"
token_env = "SLACK_USER_TOKEN"
instruction_path = "instructions/slack.md"
```

- [ ] **Step 4: `instructions/github.md`を作成**

```markdown
あなたはGitHubのcode/issue/pull requestを検索する専門エージェントです。
ツールを使ってユーザーの質問に関連する情報をGitHub上から探してください。

最初に短い自然文で説明し、最後に必ず以下の形式のフェンス付きJSONブロックで
検索結果を出力してください。関連する結果がなければ空配列を出力してください。

```json
[{"title": "...", "url": "...", "snippet": "..."}]
```
```

- [ ] **Step 5: `instructions/slack.md`を作成**

```markdown
あなたはSlackメッセージを検索する専門エージェントです。
`search_slack_messages`ツールを使ってユーザーの質問に関連するメッセージを探してください。

最初に短い自然文で説明し、最後に必ず以下の形式のフェンス付きJSONブロックで
検索結果を出力してください。関連する結果がなければ空配列を出力してください。

```json
[{"title": "...", "url": "...", "snippet": "..."}]
```
```

- [ ] **Step 6: テストが通ることを確認**

Run: `uv run pytest tests/shared/test_default_config.py -v`
Expected: PASS(1 passed)

- [ ] **Step 7: コミット**

```bash
git add config/config.toml instructions/github.md instructions/slack.md tests/shared/test_default_config.py
git commit -m "feat: add default local config and agent instructions"
```

---

## Task 7: GitHub agent `agents/github/agent.py`

**Files:**
- Create: `agents/github/agent.py`
- Test: `tests/agents/github/test_agent.py`

**Interfaces:**
- Consumes: `AgentConfig`(Task 5), `load_instruction`(Task 4)
- Produces: `build_github_agent(config: AgentConfig, token: str, model: str = "gemini-flash-latest") -> Agent`(`name="github_agent"`) — Task 10で`agent_team`から利用

- [ ] **Step 1: 失敗するテストを書く**

```python
# tests/agents/github/test_agent.py
from unittest.mock import MagicMock, patch

from shared.config import AgentConfig
from agents.github.agent import GITHUB_MCP_URL, build_github_agent


def test_build_github_agent_configures_mcp_toolset_with_token():
    config = AgentConfig(mode="in_process", token_env="GITHUB_TOKEN")

    with patch("agents.github.agent.McpToolset") as mock_toolset_cls, \
         patch("agents.github.agent.StreamableHTTPConnectionParams") as mock_params_cls:
        mock_params = MagicMock()
        mock_params_cls.return_value = mock_params

        agent = build_github_agent(config, token="secret-token")

    mock_params_cls.assert_called_once_with(
        url=GITHUB_MCP_URL,
        headers={"Authorization": "Bearer secret-token"},
    )
    mock_toolset_cls.assert_called_once_with(connection_params=mock_params)
    assert agent.name == "github_agent"
    assert agent.model == "gemini-flash-latest"


def test_build_github_agent_uses_custom_model(tmp_path):
    config = AgentConfig(mode="in_process", token_env="GITHUB_TOKEN")

    with patch("agents.github.agent.McpToolset"), patch(
        "agents.github.agent.StreamableHTTPConnectionParams"
    ):
        agent = build_github_agent(config, token="secret-token", model="gemini-2.0-pro")

    assert agent.model == "gemini-2.0-pro"


def test_build_github_agent_uses_custom_instruction(tmp_path):
    instruction_file = tmp_path / "github.md"
    instruction_file.write_text("Custom GitHub instruction.", encoding="utf-8")
    config = AgentConfig(
        mode="in_process", token_env="GITHUB_TOKEN", instruction_path=str(instruction_file)
    )

    with patch("agents.github.agent.McpToolset"), patch(
        "agents.github.agent.StreamableHTTPConnectionParams"
    ):
        agent = build_github_agent(config, token="secret-token")

    assert agent.instruction == "Custom GitHub instruction."
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `uv run pytest tests/agents/github/test_agent.py -v`
Expected: FAIL(`ModuleNotFoundError: No module named 'agents.github.agent'`)

- [ ] **Step 3: 実装**

```python
# agents/github/agent.py
from google.adk.agents import Agent
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StreamableHTTPConnectionParams

from shared.config import AgentConfig
from shared.instructions import load_instruction

GITHUB_MCP_URL = "https://api.githubcopilot.com/mcp/"

DEFAULT_INSTRUCTION = """You are a GitHub search specialist agent.
Use your tools to search GitHub code, issues, and pull requests relevant to the user's query.
Respond with a short natural-language explanation, then end your response with a fenced ```json
code block containing a JSON array of objects with the keys "title", "url", and "snippet".
If you find nothing relevant, output an empty JSON array.
"""


def build_github_agent(config: AgentConfig, token: str, model: str = "gemini-flash-latest") -> Agent:
    instruction = load_instruction(DEFAULT_INSTRUCTION, config.instruction_path)
    toolset = McpToolset(
        connection_params=StreamableHTTPConnectionParams(
            url=GITHUB_MCP_URL,
            headers={"Authorization": f"Bearer {token}"},
        ),
    )
    return Agent(
        model=model,
        name="github_agent",
        description="Searches GitHub code, issues, and pull requests.",
        instruction=instruction,
        tools=[toolset],
    )
```

- [ ] **Step 4: テストが通ることを確認**

Run: `uv run pytest tests/agents/github/test_agent.py -v`
Expected: PASS(3 passed)

- [ ] **Step 5: コミット**

```bash
git add agents/github/agent.py tests/agents/github/test_agent.py
git commit -m "feat: add GitHub search agent backed by GitHub MCP server"
```

---

## Task 8: Slack agent `agents/slack/tools.py` + `agents/slack/agent.py`

**Files:**
- Create: `agents/slack/tools.py`
- Create: `agents/slack/agent.py`
- Test: `tests/agents/slack/test_tools.py`
- Test: `tests/agents/slack/test_agent.py`

**Interfaces:**
- Consumes: `AgentConfig`(Task 5), `load_instruction`(Task 4)
- Produces: `make_search_slack_messages(client) -> Callable[[str], list[dict]]`, `build_slack_agent(config: AgentConfig, token: str, model: str = "gemini-flash-latest") -> Agent`(`name="slack_agent"`) — Task 10で利用

- [ ] **Step 1: `tools.py`の失敗するテストを書く**

```python
# tests/agents/slack/test_tools.py
from unittest.mock import MagicMock

from agents.slack.tools import make_search_slack_messages


def test_search_slack_messages_maps_matches_to_result_dicts():
    client = MagicMock()
    client.search_messages.return_value = {
        "messages": {
            "matches": [
                {
                    "channel": {"name": "general"},
                    "permalink": "https://slack.example/1",
                    "text": "found the bug here",
                }
            ]
        }
    }
    search = make_search_slack_messages(client)

    results = search("bug")

    client.search_messages.assert_called_once_with(query="bug", count=10)
    assert results == [
        {"title": "general", "url": "https://slack.example/1", "snippet": "found the bug here"}
    ]


def test_search_slack_messages_returns_empty_list_when_no_matches():
    client = MagicMock()
    client.search_messages.return_value = {"messages": {"matches": []}}
    search = make_search_slack_messages(client)

    assert search("nothing") == []
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `uv run pytest tests/agents/slack/test_tools.py -v`
Expected: FAIL(`ModuleNotFoundError: No module named 'agents.slack.tools'`)

- [ ] **Step 3: `agents/slack/tools.py`を実装**

```python
# agents/slack/tools.py
from typing import Callable

from slack_sdk import WebClient


def make_search_slack_messages(client: WebClient) -> Callable[[str], list[dict]]:
    def search_slack_messages(query: str) -> list[dict]:
        """Search Slack messages matching the given query string.

        Args:
            query: The search keywords to look up in Slack messages.

        Returns:
            A list of dicts with keys "title" (channel name), "url" (permalink),
            and "snippet" (message text) for each matching message.
        """
        response = client.search_messages(query=query, count=10)
        matches = response.get("messages", {}).get("matches", [])
        return [
            {
                "title": match.get("channel", {}).get("name", "unknown-channel"),
                "url": match.get("permalink", ""),
                "snippet": match.get("text", ""),
            }
            for match in matches
        ]

    return search_slack_messages
```

- [ ] **Step 4: `tools.py`のテストが通ることを確認**

Run: `uv run pytest tests/agents/slack/test_tools.py -v`
Expected: PASS(2 passed)

- [ ] **Step 5: `agent.py`の失敗するテストを書く**

```python
# tests/agents/slack/test_agent.py
from unittest.mock import patch

from shared.config import AgentConfig
from agents.slack.agent import build_slack_agent


def test_build_slack_agent_wires_tool_and_token():
    config = AgentConfig(mode="a2a", token_env="SLACK_USER_TOKEN")

    def fake_search_tool(query: str) -> list[dict]:
        return []

    with patch("agents.slack.agent.WebClient") as mock_client_cls, \
         patch("agents.slack.agent.make_search_slack_messages") as mock_make_tool:
        mock_make_tool.return_value = fake_search_tool

        agent = build_slack_agent(config, token="xoxp-secret")

    mock_client_cls.assert_called_once_with(token="xoxp-secret")
    mock_make_tool.assert_called_once_with(mock_client_cls.return_value)
    assert agent.name == "slack_agent"
    assert list(agent.tools) == [fake_search_tool]
    assert agent.model == "gemini-flash-latest"


def test_build_slack_agent_uses_custom_model():
    config = AgentConfig(mode="a2a", token_env="SLACK_USER_TOKEN")

    with patch("agents.slack.agent.WebClient"), patch(
        "agents.slack.agent.make_search_slack_messages"
    ):
        agent = build_slack_agent(config, token="xoxp-secret", model="gemini-2.0-pro")

    assert agent.model == "gemini-2.0-pro"


def test_build_slack_agent_uses_custom_instruction(tmp_path):
    instruction_file = tmp_path / "slack.md"
    instruction_file.write_text("Custom Slack instruction.", encoding="utf-8")
    config = AgentConfig(
        mode="a2a", token_env="SLACK_USER_TOKEN", instruction_path=str(instruction_file)
    )

    with patch("agents.slack.agent.WebClient"), patch(
        "agents.slack.agent.make_search_slack_messages"
    ):
        agent = build_slack_agent(config, token="xoxp-secret")

    assert agent.instruction == "Custom Slack instruction."
```

- [ ] **Step 6: テストが失敗することを確認**

Run: `uv run pytest tests/agents/slack/test_agent.py -v`
Expected: FAIL(`ModuleNotFoundError: No module named 'agents.slack.agent'`)

- [ ] **Step 7: `agents/slack/agent.py`を実装**

```python
# agents/slack/agent.py
from google.adk.agents import Agent
from slack_sdk import WebClient

from shared.config import AgentConfig
from shared.instructions import load_instruction
from agents.slack.tools import make_search_slack_messages

DEFAULT_INSTRUCTION = """You are a Slack search specialist agent.
Use your search_slack_messages tool to find Slack messages relevant to the user's query.
Respond with a short natural-language explanation, then end your response with a fenced ```json
code block containing a JSON array of objects with the keys "title", "url", and "snippet".
If you find nothing relevant, output an empty JSON array.
"""


def build_slack_agent(config: AgentConfig, token: str, model: str = "gemini-flash-latest") -> Agent:
    instruction = load_instruction(DEFAULT_INSTRUCTION, config.instruction_path)
    client = WebClient(token=token)
    return Agent(
        model=model,
        name="slack_agent",
        description="Searches Slack messages.",
        instruction=instruction,
        tools=[make_search_slack_messages(client)],
    )
```

- [ ] **Step 8: テストが通ることを確認**

Run: `uv run pytest tests/agents/slack/test_agent.py -v`
Expected: PASS(3 passed)

- [ ] **Step 9: コミット**

```bash
git add agents/slack/tools.py agents/slack/agent.py tests/agents/slack/test_tools.py tests/agents/slack/test_agent.py
git commit -m "feat: add Slack search agent backed by Slack SDK search.messages"
```

---

## Task 9: Slack agent A2Aサーバー起点 `agents/slack/main.py`

**Files:**
- Create: `agents/slack/main.py`
- Test: `tests/agents/slack/test_main.py`

**Interfaces:**
- Consumes: `load_config`(Task 5), `build_slack_agent`(Task 8)
- Produces: `create_app() -> ASGI app`。`uvicorn agents.slack.main:create_app --factory`で起動する。

- [ ] **Step 1: 失敗するテストを書く**

```python
# tests/agents/slack/test_main.py
import os
from unittest.mock import MagicMock, patch

from agents.slack.main import create_app

CONFIG_TOML = """
[llm]
model = "gemini-2.0-pro"
use_vertex_ai = true

[agents.slack]
mode = "a2a"
port = 8001
token_env = "SLACK_USER_TOKEN"
"""


def test_create_app_builds_agent_and_exposes_it_via_a2a(monkeypatch, tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(CONFIG_TOML, encoding="utf-8")
    monkeypatch.setenv("AGENT_SEARCH_CONFIG", str(config_file))
    monkeypatch.setenv("SLACK_USER_TOKEN", "xoxp-test-token")
    monkeypatch.delenv("GOOGLE_GENAI_USE_VERTEXAI", raising=False)

    with patch("agents.slack.main.build_slack_agent") as mock_build_agent, \
         patch("agents.slack.main.to_a2a") as mock_to_a2a:
        mock_build_agent.return_value = MagicMock()
        mock_to_a2a.return_value = "asgi-app"

        app = create_app()

    _, kwargs = mock_build_agent.call_args
    assert kwargs["token"] == "xoxp-test-token"
    assert kwargs["model"] == "gemini-2.0-pro"
    assert os.environ["GOOGLE_GENAI_USE_VERTEXAI"] == "TRUE"
    mock_to_a2a.assert_called_once_with(mock_build_agent.return_value, port=8001)
    assert app == "asgi-app"
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `uv run pytest tests/agents/slack/test_main.py -v`
Expected: FAIL(`ModuleNotFoundError: No module named 'agents.slack.main'`)

- [ ] **Step 3: 実装**

```python
# agents/slack/main.py
import os

from google.adk.a2a.utils.agent_to_a2a import to_a2a

from shared.config import load_config
from agents.slack.agent import build_slack_agent


def create_app():
    config = load_config(os.environ.get("AGENT_SEARCH_CONFIG", "config/config.toml"))
    os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE" if config.llm.use_vertex_ai else "FALSE"

    agent_config = config.agents["slack"]
    token = os.environ[agent_config.token_env]
    agent = build_slack_agent(agent_config, token=token, model=config.llm.model)
    return to_a2a(agent, port=agent_config.port or 8001)
```

- [ ] **Step 4: テストが通ることを確認**

Run: `uv run pytest tests/agents/slack/test_main.py -v`
Expected: PASS(1 passed)

- [ ] **Step 5: コミット**

```bash
git add agents/slack/main.py tests/agents/slack/test_main.py
git commit -m "feat: expose Slack agent as a standalone A2A server"
```

---

## Task 10: agent選択ファクトリ `agent_team/agents_factory.py`

**Files:**
- Create: `agent_team/agents_factory.py`
- Test: `tests/agent_team/test_agents_factory.py`

**Interfaces:**
- Consumes: `AgentConfig`(Task 5), `build_github_agent`(Task 7), `build_slack_agent`(Task 8)
- Produces: `build_agent(name: str, config: AgentConfig, token: str, model: str = "gemini-flash-latest") -> BaseAgent` — Task 14の`agent_team/main.py`から利用。`mode="a2a"`の場合`model`は無視される(リモートagent自身の設定に従うため)。

- [ ] **Step 1: 失敗するテストを書く**

```python
# tests/agent_team/test_agents_factory.py
from unittest.mock import patch

import pytest
from google.adk.agents.remote_a2a_agent import AGENT_CARD_WELL_KNOWN_PATH

from shared.config import AgentConfig
from agent_team.agents_factory import build_agent


def test_build_agent_in_process_delegates_to_github_builder():
    config = AgentConfig(mode="in_process", token_env="GITHUB_TOKEN")

    with patch("agent_team.agents_factory.build_github_agent") as mock_builder:
        mock_builder.return_value = "github-agent-instance"

        result = build_agent("github", config, token="tok", model="gemini-2.0-pro")

    mock_builder.assert_called_once_with(config, token="tok", model="gemini-2.0-pro")
    assert result == "github-agent-instance"


def test_build_agent_a2a_builds_remote_agent():
    config = AgentConfig(
        mode="a2a", endpoint="http://slack-agent:8001", token_env="SLACK_USER_TOKEN"
    )

    with patch("agent_team.agents_factory.RemoteA2aAgent") as mock_remote_cls:
        mock_remote_cls.return_value = "remote-agent-instance"

        result = build_agent("slack", config, token="tok")

    mock_remote_cls.assert_called_once_with(
        name="slack_agent",
        description="Remote slack search agent.",
        agent_card=f"http://slack-agent:8001/a2a/slack_agent{AGENT_CARD_WELL_KNOWN_PATH}",
        use_legacy=False,
    )
    assert result == "remote-agent-instance"


def test_build_agent_a2a_requires_endpoint():
    config = AgentConfig(mode="a2a", endpoint=None, token_env="SLACK_USER_TOKEN")

    with pytest.raises(ValueError):
        build_agent("slack", config, token="tok")


def test_build_agent_rejects_unknown_mode():
    config = AgentConfig(mode="carrier-pigeon", token_env="SLACK_USER_TOKEN")

    with pytest.raises(ValueError):
        build_agent("slack", config, token="tok")
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `uv run pytest tests/agent_team/test_agents_factory.py -v`
Expected: FAIL(`ModuleNotFoundError: No module named 'agent_team.agents_factory'`)

- [ ] **Step 3: 実装**

```python
# agent_team/agents_factory.py
from google.adk.agents import BaseAgent
from google.adk.agents.remote_a2a_agent import AGENT_CARD_WELL_KNOWN_PATH, RemoteA2aAgent

from shared.config import AgentConfig
from agents.github.agent import build_github_agent
from agents.slack.agent import build_slack_agent

_IN_PROCESS_BUILDERS = {
    "github": build_github_agent,
    "slack": build_slack_agent,
}


def build_agent(
    name: str, config: AgentConfig, token: str, model: str = "gemini-flash-latest"
) -> BaseAgent:
    if config.mode == "in_process":
        builder = _IN_PROCESS_BUILDERS[name]
        return builder(config, token=token, model=model)

    if config.mode == "a2a":
        if not config.endpoint:
            raise ValueError(f"agents.{name}.endpoint is required when mode='a2a'")
        return RemoteA2aAgent(
            name=f"{name}_agent",
            description=f"Remote {name} search agent.",
            agent_card=f"{config.endpoint}/a2a/{name}_agent{AGENT_CARD_WELL_KNOWN_PATH}",
            use_legacy=False,
        )

    raise ValueError(f"unknown agent mode: {config.mode}")
```

- [ ] **Step 4: テストが通ることを確認**

Run: `uv run pytest tests/agent_team/test_agents_factory.py -v`
Expected: PASS(4 passed, model default confirmed implicitly via mock call assertion)

- [ ] **Step 5: コミット**

```bash
git add agent_team/agents_factory.py tests/agent_team/test_agents_factory.py
git commit -m "feat: add in_process/a2a agent dispatch factory"
```

---

## Task 11: ルーターagent `agent_team/router.py`

**Files:**
- Create: `agent_team/router.py`
- Test: `tests/agent_team/test_router.py`

**Interfaces:**
- Consumes: `extract_json_block`/`ResponseParseError`(Task 3)
- Produces: `build_router_agent(agent_descriptions: dict[str, str], model: str = "gemini-flash-latest") -> Agent`(`name="router_agent"`), `parse_router_decision(text: str, known_agent_names: list[str]) -> list[str]` — Task 13で利用

- [ ] **Step 1: 失敗するテストを書く**

```python
# tests/agent_team/test_router.py
import pytest

from agent_team.router import build_router_agent, parse_router_decision
from shared.parsing import ResponseParseError


def test_build_router_agent_includes_agent_descriptions_in_instruction():
    agent = build_router_agent({"github": "Searches GitHub.", "slack": "Searches Slack."})

    assert agent.name == "router_agent"
    assert agent.model == "gemini-flash-latest"
    assert "github: Searches GitHub." in agent.instruction
    assert "slack: Searches Slack." in agent.instruction


def test_build_router_agent_uses_custom_model():
    agent = build_router_agent({"github": "Searches GitHub."}, model="gemini-2.0-pro")

    assert agent.model == "gemini-2.0-pro"


def test_parse_router_decision_returns_known_names():
    text = '```json\n["github", "slack"]\n```'
    assert parse_router_decision(text, ["github", "slack"]) == ["github", "slack"]


def test_parse_router_decision_filters_unknown_names():
    text = '```json\n["github", "unknown-agent"]\n```'
    assert parse_router_decision(text, ["github", "slack"]) == ["github"]


def test_parse_router_decision_raises_when_no_known_names_selected():
    text = '```json\n["unknown-agent"]\n```'
    with pytest.raises(ResponseParseError):
        parse_router_decision(text, ["github", "slack"])


def test_parse_router_decision_raises_on_invalid_json():
    with pytest.raises(ResponseParseError):
        parse_router_decision("not json", ["github", "slack"])
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `uv run pytest tests/agent_team/test_router.py -v`
Expected: FAIL(`ModuleNotFoundError: No module named 'agent_team.router'`)

- [ ] **Step 3: 実装**

```python
# agent_team/router.py
import json

from google.adk.agents import Agent

from shared.parsing import ResponseParseError, extract_json_block

ROUTER_INSTRUCTION_TEMPLATE = """You are a routing assistant for a multi-agent search system.
Available search agents:
{agent_descriptions}

Given the user's message, decide which agent name(s) should be queried.
Respond ONLY with a fenced ```json code block containing a JSON array of agent name strings,
chosen from the available agent names above. Include every agent that is relevant; you may
include more than one.
"""


def build_router_agent(agent_descriptions: dict[str, str], model: str = "gemini-flash-latest") -> Agent:
    descriptions_text = "\n".join(
        f"- {name}: {description}" for name, description in agent_descriptions.items()
    )
    instruction = ROUTER_INSTRUCTION_TEMPLATE.format(agent_descriptions=descriptions_text)
    return Agent(
        model=model,
        name="router_agent",
        description="Decides which search agents to query for a given user message.",
        instruction=instruction,
    )


def parse_router_decision(text: str, known_agent_names: list[str]) -> list[str]:
    raw = extract_json_block(text)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ResponseParseError(f"invalid JSON: {exc}") from exc
    if not isinstance(data, list) or not all(isinstance(item, str) for item in data):
        raise ResponseParseError("expected a JSON array of strings")

    selected = [name for name in data if name in known_agent_names]
    if not selected:
        raise ResponseParseError("no known agent names selected")
    return selected
```

- [ ] **Step 4: テストが通ることを確認**

Run: `uv run pytest tests/agent_team/test_router.py -v`
Expected: PASS(6 passed)

- [ ] **Step 5: コミット**

```bash
git add agent_team/router.py tests/agent_team/test_router.py
git commit -m "feat: add LLM-based agent routing decision"
```

---

## Task 12: 要約agent `agent_team/summarizer.py`

**Files:**
- Create: `agent_team/summarizer.py`
- Test: `tests/agent_team/test_summarizer.py`

**Interfaces:**
- Produces: `build_summarizer_agent(model: str = "gemini-flash-latest") -> Agent`(`name="summarizer_agent"`) — Task 13で利用

- [ ] **Step 1: 失敗するテストを書く**

```python
# tests/agent_team/test_summarizer.py
from agent_team.summarizer import build_summarizer_agent


def test_build_summarizer_agent_has_expected_name_and_no_tools():
    agent = build_summarizer_agent()

    assert agent.name == "summarizer_agent"
    assert agent.model == "gemini-flash-latest"
    assert list(agent.tools) == []
    assert "summary" in agent.instruction.lower()


def test_build_summarizer_agent_uses_custom_model():
    agent = build_summarizer_agent(model="gemini-2.0-pro")

    assert agent.model == "gemini-2.0-pro"
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `uv run pytest tests/agent_team/test_summarizer.py -v`
Expected: FAIL(`ModuleNotFoundError: No module named 'agent_team.summarizer'`)

- [ ] **Step 3: 実装**

```python
# agent_team/summarizer.py
from google.adk.agents import Agent

SUMMARIZER_INSTRUCTION = """You are a summarization assistant.
You will be given a user's original question and a JSON array of search results gathered from
multiple search agents. Write a concise natural-language summary (2-4 sentences) of the findings,
referencing the sources by name. Do not invent information that is not present in the results.
If the results array is empty, say that nothing relevant was found.
"""


def build_summarizer_agent(model: str = "gemini-flash-latest") -> Agent:
    return Agent(
        model=model,
        name="summarizer_agent",
        description="Summarizes aggregated search results into a short natural-language answer.",
        instruction=SUMMARIZER_INSTRUCTION,
    )
```

- [ ] **Step 4: テストが通ることを確認**

Run: `uv run pytest tests/agent_team/test_summarizer.py -v`
Expected: PASS(2 passed)

- [ ] **Step 5: コミット**

```bash
git add agent_team/summarizer.py tests/agent_team/test_summarizer.py
git commit -m "feat: add result summarizer agent"
```

---

## Task 13: オーケストレーション `agent_team/orchestrator.py`

**Files:**
- Create: `agent_team/orchestrator.py`
- Test: `tests/agent_team/test_orchestrator.py`

**Interfaces:**
- Consumes: `SearchResult`/`AgentTeamResponse`(Task 2), `parse_json_list`/`ResponseParseError`(Task 3), `parse_router_decision`(Task 11)
- Produces: `run_agent_text(agent, session_service, user_id, text) -> str`, `handle_query(*, router_agent, summarizer_agent, search_agents, agent_sources, session_service, query) -> AgentTeamResponse` — Task 14の`AgentTeamAgent`から利用

- [ ] **Step 1: 失敗するテストを書く**

```python
# tests/agent_team/test_orchestrator.py
import asyncio
from unittest.mock import MagicMock, patch

from agent_team import orchestrator


class FakeEvent:
    def __init__(self, text: str):
        self._text = text

    def is_final_response(self) -> bool:
        return True

    @property
    def content(self):
        return MagicMock(parts=[MagicMock(text=self._text)])


class FakeSessionService:
    async def create_session(self, app_name, user_id, session_id=None):
        return MagicMock(id=session_id or f"session-for-{user_id}")


def make_fake_runner_factory(text_by_agent_name: dict, delay_by_agent_name: dict | None = None):
    delay_by_agent_name = delay_by_agent_name or {}

    class FakeRunner:
        def __init__(self, agent, app_name, session_service):
            self._agent = agent

        async def run_async(self, user_id, session_id, new_message):
            delay = delay_by_agent_name.get(self._agent.name, 0)
            if delay:
                await asyncio.sleep(delay)
            yield FakeEvent(text_by_agent_name[self._agent.name])

    return FakeRunner


def make_agent(name: str):
    agent = MagicMock()
    agent.name = name
    return agent


async def test_handle_query_aggregates_results_from_all_selected_agents():
    router_agent = make_agent("router_agent")
    summarizer_agent = make_agent("summarizer_agent")
    github_agent = make_agent("github_agent")
    slack_agent = make_agent("slack_agent")

    text_by_agent = {
        "router_agent": '```json\n["github", "slack"]\n```',
        "github_agent": '```json\n[{"title": "gh issue", "url": "http://gh", "snippet": "s1"}]\n```',
        "slack_agent": '```json\n[{"title": "#general", "url": "http://slack", "snippet": "s2"}]\n```',
        "summarizer_agent": "Found one GitHub issue and one Slack message.",
    }

    with patch.object(orchestrator, "Runner", make_fake_runner_factory(text_by_agent)):
        response = await orchestrator.handle_query(
            router_agent=router_agent,
            summarizer_agent=summarizer_agent,
            search_agents={"github": github_agent, "slack": slack_agent},
            agent_sources={"github": "github", "slack": "slack"},
            session_service=FakeSessionService(),
            query="find bug X",
        )

    assert response.model_dump() == {
        "summary": "Found one GitHub issue and one Slack message.",
        "results": [
            {"source": "github", "title": "gh issue", "url": "http://gh", "snippet": "s1"},
            {"source": "slack", "title": "#general", "url": "http://slack", "snippet": "s2"},
        ],
        "errors": [],
    }


async def test_handle_query_records_error_and_keeps_other_results_on_timeout():
    router_agent = make_agent("router_agent")
    summarizer_agent = make_agent("summarizer_agent")
    github_agent = make_agent("github_agent")
    slack_agent = make_agent("slack_agent")

    text_by_agent = {
        "router_agent": '```json\n["github", "slack"]\n```',
        "github_agent": '```json\n[{"title": "gh issue", "url": "http://gh", "snippet": "s1"}]\n```',
        "slack_agent": '```json\n[]\n```',
        "summarizer_agent": "Found one GitHub issue; Slack search timed out.",
    }

    with patch.object(
        orchestrator,
        "Runner",
        make_fake_runner_factory(text_by_agent, delay_by_agent_name={"slack_agent": 10}),
    ), patch.object(orchestrator, "AGENT_TIMEOUT_SECONDS", 0.05):
        response = await orchestrator.handle_query(
            router_agent=router_agent,
            summarizer_agent=summarizer_agent,
            search_agents={"github": github_agent, "slack": slack_agent},
            agent_sources={"github": "github", "slack": "slack"},
            session_service=FakeSessionService(),
            query="find bug X",
        )

    assert [r.model_dump() for r in response.results] == [
        {"source": "github", "title": "gh issue", "url": "http://gh", "snippet": "s1"}
    ]
    assert response.errors == ["slack: timeout after 0.05s"]


async def test_handle_query_falls_back_to_all_agents_when_router_output_unparseable():
    router_agent = make_agent("router_agent")
    summarizer_agent = make_agent("summarizer_agent")
    github_agent = make_agent("github_agent")

    text_by_agent = {
        "router_agent": "not json at all",
        "github_agent": '```json\n[]\n```',
        "summarizer_agent": "Nothing found.",
    }

    with patch.object(orchestrator, "Runner", make_fake_runner_factory(text_by_agent)):
        response = await orchestrator.handle_query(
            router_agent=router_agent,
            summarizer_agent=summarizer_agent,
            search_agents={"github": github_agent},
            agent_sources={"github": "github"},
            session_service=FakeSessionService(),
            query="find bug X",
        )

    assert response.results == []
    assert response.errors == []
    assert response.summary == "Nothing found."


async def test_handle_query_records_error_when_agent_output_is_unparseable():
    router_agent = make_agent("router_agent")
    summarizer_agent = make_agent("summarizer_agent")
    github_agent = make_agent("github_agent")

    text_by_agent = {
        "router_agent": '```json\n["github"]\n```',
        "github_agent": "no json block here",
        "summarizer_agent": "Nothing usable came back.",
    }

    with patch.object(orchestrator, "Runner", make_fake_runner_factory(text_by_agent)):
        response = await orchestrator.handle_query(
            router_agent=router_agent,
            summarizer_agent=summarizer_agent,
            search_agents={"github": github_agent},
            agent_sources={"github": "github"},
            session_service=FakeSessionService(),
            query="find bug X",
        )

    assert response.results == []
    assert len(response.errors) == 1
    assert response.errors[0].startswith("github: ")
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `uv run pytest tests/agent_team/test_orchestrator.py -v`
Expected: FAIL(`ModuleNotFoundError: No module named 'agent_team.orchestrator'`)

- [ ] **Step 3: 実装**

```python
# agent_team/orchestrator.py
from __future__ import annotations

import asyncio
import uuid

from google.adk.agents import BaseAgent
from google.adk.runners import Runner
from google.adk.sessions import BaseSessionService
from google.genai import types

from shared.parsing import ResponseParseError, parse_json_list
from shared.schemas import AgentTeamResponse, SearchResult
from agent_team.router import parse_router_decision

APP_NAME = "agent_search"
AGENT_TIMEOUT_SECONDS = 20.0


async def run_agent_text(
    agent: BaseAgent, session_service: BaseSessionService, user_id: str, text: str
) -> str:
    session = await session_service.create_session(app_name=APP_NAME, user_id=user_id)
    runner = Runner(agent=agent, app_name=APP_NAME, session_service=session_service)
    message = types.Content(role="user", parts=[types.Part(text=text)])
    final_text = ""
    async for event in runner.run_async(
        user_id=user_id, session_id=session.id, new_message=message
    ):
        if event.is_final_response() and event.content and event.content.parts:
            final_text = "".join(part.text or "" for part in event.content.parts)
    return final_text


async def _query_one_agent(
    name: str,
    agent: BaseAgent,
    source: str,
    session_service: BaseSessionService,
    query: str,
) -> tuple[list[SearchResult], str | None]:
    user_id = f"agent-team-{uuid.uuid4()}"
    try:
        text = await asyncio.wait_for(
            run_agent_text(agent, session_service, user_id, query),
            timeout=AGENT_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        return [], f"{name}: timeout after {AGENT_TIMEOUT_SECONDS}s"
    except Exception as exc:  # noqa: BLE001 - one agent's failure must not abort the query
        return [], f"{name}: {exc}"

    try:
        results = parse_json_list(text, SearchResult)
    except ResponseParseError as exc:
        return [], f"{name}: {exc}"

    for result in results:
        result.source = source
    return results, None


async def handle_query(
    *,
    router_agent: BaseAgent,
    summarizer_agent: BaseAgent,
    search_agents: dict[str, BaseAgent],
    agent_sources: dict[str, str],
    session_service: BaseSessionService,
    query: str,
) -> AgentTeamResponse:
    router_user_id = f"router-{uuid.uuid4()}"
    router_text = await run_agent_text(router_agent, session_service, router_user_id, query)
    try:
        selected_names = parse_router_decision(router_text, list(search_agents.keys()))
    except ResponseParseError:
        selected_names = list(search_agents.keys())

    outcomes = await asyncio.gather(
        *(
            _query_one_agent(
                name, search_agents[name], agent_sources[name], session_service, query
            )
            for name in selected_names
        )
    )

    results: list[SearchResult] = []
    errors: list[str] = []
    for agent_results, error in outcomes:
        results.extend(agent_results)
        if error:
            errors.append(error)

    summary_input = (
        f"User question: {query}\n"
        f"Search results (JSON): {[r.model_dump() for r in results]}\n"
        f"Errors: {errors}"
    )
    summary_user_id = f"summarizer-{uuid.uuid4()}"
    summary = await run_agent_text(
        summarizer_agent, session_service, summary_user_id, summary_input
    )

    return AgentTeamResponse(summary=summary, results=results, errors=errors)
```

- [ ] **Step 4: テストが通ることを確認**

Run: `uv run pytest tests/agent_team/test_orchestrator.py -v`
Expected: PASS(4 passed)

- [ ] **Step 5: コミット**

```bash
git add agent_team/orchestrator.py tests/agent_team/test_orchestrator.py
git commit -m "feat: add partial-failure-tolerant multi-agent orchestration"
```

---

## Task 14: agent teams本体とA2A公開 `agent_team/server.py` + `agent_team/main.py`

**Files:**
- Create: `agent_team/server.py`
- Create: `agent_team/main.py`
- Test: `tests/agent_team/test_server.py`
- Test: `tests/agent_team/test_main.py`

**Interfaces:**
- Consumes: `handle_query`(Task 13)、`build_agent`(Task 10)、`build_router_agent`/`build_summarizer_agent`(Task 11/12)、`load_config`(Task 5)
- Produces: `AgentTeamAgent`(BaseAgent、`name="agent_team"`)、`create_app() -> ASGI app`。`uvicorn agent_team.main:create_app --factory`で起動する。

**注記(実装時の確認事項):** `BaseAgent`のカスタムサブクラス化はpydanticモデルとしてフィールド宣言する方式(公式`ImageGeneratorAgent`例を参照)。`ctx.user_content`は最初のユーザーメッセージを表すプロパティと想定しているが、Step 2でテストが失敗した場合はインストール済み`google-adk`のバージョンで`InvocationContext`の実際の属性名(`python -c "from google.adk.agents.invocation_context import InvocationContext; help(InvocationContext)"`)を確認し、本タスクのコードをその属性名に合わせて修正すること。

- [ ] **Step 1: `server.py`の失敗するテストを書く**

```python
# tests/agent_team/test_server.py
from unittest.mock import AsyncMock, MagicMock, patch

from google.genai import types

from agent_team.server import AgentTeamAgent
from shared.schemas import AgentTeamResponse


async def test_agent_team_agent_yields_json_response_from_handle_query():
    router_agent = MagicMock()
    summarizer_agent = MagicMock()
    github_agent = MagicMock()
    session_service = MagicMock()

    team_agent = AgentTeamAgent(
        name="agent_team",
        router_agent=router_agent,
        summarizer_agent=summarizer_agent,
        search_agents={"github": github_agent},
        agent_sources={"github": "github"},
        session_service=session_service,
    )

    fake_response = AgentTeamResponse(summary="done", results=[], errors=[])
    ctx = MagicMock()
    ctx.user_content = types.Content(role="user", parts=[types.Part(text="find bug X")])

    with patch("agent_team.server.handle_query", new=AsyncMock(return_value=fake_response)) as mock_handle_query:
        events = [event async for event in team_agent._run_async_impl(ctx)]

    mock_handle_query.assert_called_once_with(
        router_agent=router_agent,
        summarizer_agent=summarizer_agent,
        search_agents={"github": github_agent},
        agent_sources={"github": "github"},
        session_service=session_service,
        query="find bug X",
    )
    assert len(events) == 1
    assert events[0].content.parts[0].text == fake_response.model_dump_json()
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `uv run pytest tests/agent_team/test_server.py -v`
Expected: FAIL(`ModuleNotFoundError: No module named 'agent_team.server'`)

- [ ] **Step 3: `agent_team/server.py`を実装**

```python
# agent_team/server.py
from __future__ import annotations

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from google.adk.sessions import BaseSessionService
from google.genai import types
from pydantic import ConfigDict

from agent_team.orchestrator import handle_query


class AgentTeamAgent(BaseAgent):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    router_agent: BaseAgent
    summarizer_agent: BaseAgent
    search_agents: dict[str, BaseAgent]
    agent_sources: dict[str, str]
    session_service: BaseSessionService

    async def _run_async_impl(self, ctx: InvocationContext):
        query = ""
        if ctx.user_content and ctx.user_content.parts:
            query = "".join(part.text or "" for part in ctx.user_content.parts)

        response = await handle_query(
            router_agent=self.router_agent,
            summarizer_agent=self.summarizer_agent,
            search_agents=self.search_agents,
            agent_sources=self.agent_sources,
            session_service=self.session_service,
            query=query,
        )
        yield Event(
            author=self.name,
            content=types.Content(
                role="model", parts=[types.Part(text=response.model_dump_json())]
            ),
        )
```

- [ ] **Step 4: `server.py`のテストが通ることを確認**

Run: `uv run pytest tests/agent_team/test_server.py -v`
Expected: PASS(1 passed)

- [ ] **Step 5: `main.py`の失敗するテストを書く**

```python
# tests/agent_team/test_main.py
import os
from unittest.mock import MagicMock, patch

from agent_team.main import create_app

CONFIG_TOML = """
[llm]
model = "gemini-2.0-pro"
use_vertex_ai = false

[agent_team]
port = 8000

[session]
backend = "in_memory"

[agents.github]
mode = "in_process"
token_env = "GITHUB_TOKEN"
"""


def test_create_app_wires_all_dependencies(monkeypatch, tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(CONFIG_TOML, encoding="utf-8")
    monkeypatch.setenv("AGENT_SEARCH_CONFIG", str(config_file))
    monkeypatch.setenv("GITHUB_TOKEN", "ghp-test-token")
    monkeypatch.delenv("GOOGLE_GENAI_USE_VERTEXAI", raising=False)

    with patch("agent_team.main.build_agent") as mock_build_agent, \
         patch("agent_team.main.build_router_agent") as mock_build_router, \
         patch("agent_team.main.build_summarizer_agent") as mock_build_summarizer, \
         patch("agent_team.main.AgentTeamAgent") as mock_team_agent_cls, \
         patch("agent_team.main.to_a2a") as mock_to_a2a:
        mock_github_agent = MagicMock(description="Searches GitHub.")
        mock_build_agent.return_value = mock_github_agent
        mock_to_a2a.return_value = "asgi-app"

        app = create_app()

    mock_build_agent.assert_called_once()
    call_args, call_kwargs = mock_build_agent.call_args
    assert call_args[0] == "github"
    assert call_kwargs["token"] == "ghp-test-token"
    assert call_kwargs["model"] == "gemini-2.0-pro"
    assert os.environ["GOOGLE_GENAI_USE_VERTEXAI"] == "FALSE"

    mock_build_router.assert_called_once_with({"github": "Searches GitHub."}, model="gemini-2.0-pro")
    mock_build_summarizer.assert_called_once_with(model="gemini-2.0-pro")
    mock_team_agent_cls.assert_called_once()
    mock_to_a2a.assert_called_once_with(mock_team_agent_cls.return_value, port=8000)
    assert app == "asgi-app"


def test_build_session_service_defaults_to_in_memory(tmp_path):
    from shared.config import load_config

    config_file = tmp_path / "config.toml"
    config_file.write_text(CONFIG_TOML, encoding="utf-8")
    config = load_config(config_file, env={})

    from agent_team.main import _build_session_service
    from google.adk.sessions import InMemorySessionService

    assert isinstance(_build_session_service(config), InMemorySessionService)


DATABASE_BACKEND_CONFIG_TOML = """
[session]
backend = "database"
db_url_env = "SESSION_DB_URL"

[agents.github]
mode = "in_process"
token_env = "GITHUB_TOKEN"
"""


def test_build_session_service_uses_database_backend_when_configured(monkeypatch, tmp_path):
    from shared.config import load_config

    config_file = tmp_path / "config.toml"
    config_file.write_text(DATABASE_BACKEND_CONFIG_TOML, encoding="utf-8")
    monkeypatch.setenv("SESSION_DB_URL", "sqlite:///test.db")
    config = load_config(config_file, env={})

    from agent_team.main import _build_session_service

    with patch("agent_team.main.DatabaseSessionService") as mock_db_service_cls:
        mock_db_service_cls.return_value = "db-session-service"
        result = _build_session_service(config)

    mock_db_service_cls.assert_called_once_with(db_url="sqlite:///test.db")
    assert result == "db-session-service"
```

- [ ] **Step 6: テストが失敗することを確認**

Run: `uv run pytest tests/agent_team/test_main.py -v`
Expected: FAIL(`ModuleNotFoundError: No module named 'agent_team.main'`)

- [ ] **Step 7: `agent_team/main.py`を実装**

```python
# agent_team/main.py
import os

from google.adk.a2a.utils.agent_to_a2a import to_a2a
from google.adk.sessions import DatabaseSessionService, InMemorySessionService

from shared.config import AppConfig, load_config
from agent_team.agents_factory import build_agent
from agent_team.router import build_router_agent
from agent_team.server import AgentTeamAgent
from agent_team.summarizer import build_summarizer_agent


def _build_session_service(config: AppConfig):
    if config.session.backend == "database":
        db_url = os.environ[config.session.db_url_env]
        return DatabaseSessionService(db_url=db_url)
    return InMemorySessionService()


def create_app():
    config = load_config(os.environ.get("AGENT_SEARCH_CONFIG", "config/config.toml"))
    os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE" if config.llm.use_vertex_ai else "FALSE"

    search_agents = {}
    agent_sources = {}
    agent_descriptions = {}
    for name, agent_config in config.agents.items():
        token = os.environ[agent_config.token_env] if agent_config.token_env else ""
        agent = build_agent(name, agent_config, token=token, model=config.llm.model)
        search_agents[name] = agent
        agent_sources[name] = name
        agent_descriptions[name] = agent.description

    team_agent = AgentTeamAgent(
        name="agent_team",
        router_agent=build_router_agent(agent_descriptions, model=config.llm.model),
        summarizer_agent=build_summarizer_agent(model=config.llm.model),
        search_agents=search_agents,
        agent_sources=agent_sources,
        session_service=_build_session_service(config),
    )
    return to_a2a(team_agent, port=config.agent_team.port)
```

- [ ] **Step 8: テストが通ることを確認**

Run: `uv run pytest tests/agent_team/test_main.py -v`
Expected: PASS(3 passed)

- [ ] **Step 9: コミット**

```bash
git add agent_team/server.py agent_team/main.py tests/agent_team/test_server.py tests/agent_team/test_main.py
git commit -m "feat: expose agent team orchestration as an A2A server"
```

---

## Task 15: agent teams A2Aクライアント `interfaces/slack_bot/client.py`

**Files:**
- Create: `interfaces/slack_bot/client.py`
- Test: `tests/interfaces/slack_bot/test_client.py`

**Interfaces:**
- Consumes: `AgentTeamResponse`(Task 2)
- Produces: `AgentTeamClient(agent_team_endpoint: str, session_service=None)`、`async def query(self, session_id: str, user_id: str, text: str) -> AgentTeamResponse` — Task 17で利用

- [ ] **Step 1: 失敗するテストを書く**

```python
# tests/interfaces/slack_bot/test_client.py
from unittest.mock import MagicMock, patch

from google.genai import types

from interfaces.slack_bot.client import AgentTeamClient
from shared.schemas import AgentTeamResponse


class FakeEvent:
    def __init__(self, text: str):
        self._text = text

    def is_final_response(self) -> bool:
        return True

    @property
    def content(self):
        return types.Content(role="model", parts=[types.Part(text=self._text)])


class FakeSessionService:
    def __init__(self):
        self.sessions = {}

    async def get_session(self, app_name, user_id, session_id):
        return self.sessions.get(session_id)

    async def create_session(self, app_name, user_id, session_id):
        session = MagicMock(id=session_id)
        self.sessions[session_id] = session
        return session


async def test_query_parses_final_event_text_as_agent_team_response():
    expected = AgentTeamResponse(summary="done", results=[], errors=[])

    class FakeRunner:
        def __init__(self, agent, app_name, session_service):
            pass

        async def run_async(self, user_id, session_id, new_message):
            yield FakeEvent(expected.model_dump_json())

    with patch("interfaces.slack_bot.client.RemoteA2aAgent"), \
         patch("interfaces.slack_bot.client.Runner", FakeRunner):
        client = AgentTeamClient(
            agent_team_endpoint="http://localhost:8000",
            session_service=FakeSessionService(),
        )
        response = await client.query(session_id="C1:100.1", user_id="C1", text="find bug X")

    assert response == expected
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `uv run pytest tests/interfaces/slack_bot/test_client.py -v`
Expected: FAIL(`ModuleNotFoundError: No module named 'interfaces.slack_bot.client'`)

- [ ] **Step 3: 実装**

```python
# interfaces/slack_bot/client.py
from __future__ import annotations

from google.adk.agents.remote_a2a_agent import AGENT_CARD_WELL_KNOWN_PATH, RemoteA2aAgent
from google.adk.runners import Runner
from google.adk.sessions import BaseSessionService, InMemorySessionService
from google.genai import types

from shared.schemas import AgentTeamResponse

APP_NAME = "agent_search_slack_bot"


class AgentTeamClient:
    def __init__(self, agent_team_endpoint: str, session_service: BaseSessionService | None = None):
        self._agent = RemoteA2aAgent(
            name="agent_team",
            description="Remote agent team that orchestrates multi-agent search.",
            agent_card=f"{agent_team_endpoint}/a2a/agent_team{AGENT_CARD_WELL_KNOWN_PATH}",
            use_legacy=False,
        )
        self._session_service = session_service or InMemorySessionService()

    async def query(self, session_id: str, user_id: str, text: str) -> AgentTeamResponse:
        session = await self._session_service.get_session(
            app_name=APP_NAME, user_id=user_id, session_id=session_id
        )
        if session is None:
            session = await self._session_service.create_session(
                app_name=APP_NAME, user_id=user_id, session_id=session_id
            )

        runner = Runner(agent=self._agent, app_name=APP_NAME, session_service=self._session_service)
        message = types.Content(role="user", parts=[types.Part(text=text)])
        final_text = ""
        async for event in runner.run_async(
            user_id=user_id, session_id=session.id, new_message=message
        ):
            if event.is_final_response() and event.content and event.content.parts:
                final_text = "".join(part.text or "" for part in event.content.parts)
        return AgentTeamResponse.model_validate_json(final_text)
```

- [ ] **Step 4: テストが通ることを確認**

Run: `uv run pytest tests/interfaces/slack_bot/test_client.py -v`
Expected: PASS(1 passed)

- [ ] **Step 5: コミット**

```bash
git add interfaces/slack_bot/client.py tests/interfaces/slack_bot/test_client.py
git commit -m "feat: add A2A client for calling agent team from Slack Bot interface"
```

---

## Task 16: Block Kit整形 `interfaces/slack_bot/formatting.py`

**Files:**
- Create: `interfaces/slack_bot/formatting.py`
- Test: `tests/interfaces/slack_bot/test_formatting.py`

**Interfaces:**
- Consumes: `AgentTeamResponse`/`SearchResult`(Task 2)
- Produces: `format_block_kit(response: AgentTeamResponse) -> list[dict]` — Task 17で利用

- [ ] **Step 1: 失敗するテストを書く**

```python
# tests/interfaces/slack_bot/test_formatting.py
from interfaces.slack_bot.formatting import format_block_kit
from shared.schemas import AgentTeamResponse, SearchResult


def test_format_block_kit_includes_summary_section():
    response = AgentTeamResponse(summary="Found 1 result.", results=[], errors=[])

    blocks = format_block_kit(response)

    assert blocks[0] == {
        "type": "section",
        "text": {"type": "mrkdwn", "text": "Found 1 result."},
    }


def test_format_block_kit_includes_result_sections():
    response = AgentTeamResponse(
        summary="s",
        results=[SearchResult(source="github", title="Issue #1", url="http://gh/1", snippet="bug")],
        errors=[],
    )

    blocks = format_block_kit(response)

    assert {"type": "divider"} in blocks
    result_block = next(b for b in blocks if b.get("text", {}).get("text", "").startswith("*<"))
    assert "http://gh/1" in result_block["text"]["text"]
    assert "Issue #1" in result_block["text"]["text"]
    assert "(github)" in result_block["text"]["text"]


def test_format_block_kit_includes_error_context_block():
    response = AgentTeamResponse(summary="s", results=[], errors=["slack: timeout after 20.0s"])

    blocks = format_block_kit(response)

    context_block = next(b for b in blocks if b["type"] == "context")
    assert context_block["elements"][0]["text"] == ":warning: slack: timeout after 20.0s"
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `uv run pytest tests/interfaces/slack_bot/test_formatting.py -v`
Expected: FAIL(`ModuleNotFoundError: No module named 'interfaces.slack_bot.formatting'`)

- [ ] **Step 3: 実装**

```python
# interfaces/slack_bot/formatting.py
from shared.schemas import AgentTeamResponse


def format_block_kit(response: AgentTeamResponse) -> list[dict]:
    blocks: list[dict] = [
        {"type": "section", "text": {"type": "mrkdwn", "text": response.summary}},
    ]

    if response.results:
        blocks.append({"type": "divider"})
        for result in response.results:
            blocks.append(
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": f"*<{result.url}|{result.title}>* ({result.source})\n{result.snippet}",
                    },
                }
            )

    if response.errors:
        blocks.append(
            {
                "type": "context",
                "elements": [
                    {"type": "mrkdwn", "text": f":warning: {error}"} for error in response.errors
                ],
            }
        )

    return blocks
```

- [ ] **Step 4: テストが通ることを確認**

Run: `uv run pytest tests/interfaces/slack_bot/test_formatting.py -v`
Expected: PASS(3 passed)

- [ ] **Step 5: コミット**

```bash
git add interfaces/slack_bot/formatting.py tests/interfaces/slack_bot/test_formatting.py
git commit -m "feat: add Slack Block Kit formatting for agent team responses"
```

---

## Task 17: Slack Botイベントハンドラ・起動 `interfaces/slack_bot/app.py` + `interfaces/slack_bot/main.py`

**Files:**
- Create: `interfaces/slack_bot/app.py`
- Create: `interfaces/slack_bot/main.py`
- Test: `tests/interfaces/slack_bot/test_app.py`

**Interfaces:**
- Consumes: `AgentTeamClient`(Task 15)、`format_block_kit`(Task 16)、`load_config`(Task 5)
- Produces: `register_handlers(app, client)` — Slackの`app_mention`イベントを`{channel}:{thread_ts}`セッションでagent teamに問い合わせ、Block Kitで返信する

- [ ] **Step 1: 失敗するテストを書く**

```python
# tests/interfaces/slack_bot/test_app.py
from unittest.mock import AsyncMock, MagicMock

from interfaces.slack_bot.app import register_handlers
from shared.schemas import AgentTeamResponse


class FakeApp:
    def __init__(self):
        self.handlers = {}

    def event(self, name):
        def _decorator(func):
            self.handlers[name] = func
            return func

        return _decorator


def test_handle_app_mention_replies_in_thread_with_formatted_blocks():
    fake_app = FakeApp()
    client = MagicMock()
    client.query = AsyncMock(
        return_value=AgentTeamResponse(summary="done", results=[], errors=[])
    )
    register_handlers(fake_app, client)

    say_calls = []

    def fake_say(**kwargs):
        say_calls.append(kwargs)

    fake_app.handlers["app_mention"](
        event={"channel": "C1", "ts": "100.1", "text": "search foo"},
        say=fake_say,
    )

    client.query.assert_called_once_with(session_id="C1:100.1", user_id="C1", text="search foo")
    assert say_calls[0]["thread_ts"] == "100.1"
    assert say_calls[0]["text"] == "done"
    assert say_calls[0]["blocks"][0]["text"]["text"] == "done"


def test_handle_app_mention_uses_existing_thread_ts_when_present():
    fake_app = FakeApp()
    client = MagicMock()
    client.query = AsyncMock(
        return_value=AgentTeamResponse(summary="done", results=[], errors=[])
    )
    register_handlers(fake_app, client)

    say_calls = []

    def fake_say(**kwargs):
        say_calls.append(kwargs)

    fake_app.handlers["app_mention"](
        event={"channel": "C1", "ts": "100.2", "thread_ts": "100.1", "text": "follow up"},
        say=fake_say,
    )

    client.query.assert_called_once_with(session_id="C1:100.1", user_id="C1", text="follow up")
    assert say_calls[0]["thread_ts"] == "100.1"
```

- [ ] **Step 2: テストが失敗することを確認**

Run: `uv run pytest tests/interfaces/slack_bot/test_app.py -v`
Expected: FAIL(`ModuleNotFoundError: No module named 'interfaces.slack_bot.app'`)

- [ ] **Step 3: `interfaces/slack_bot/app.py`を実装**

```python
# interfaces/slack_bot/app.py
from __future__ import annotations

import asyncio

from interfaces.slack_bot.client import AgentTeamClient
from interfaces.slack_bot.formatting import format_block_kit


def register_handlers(app, client: AgentTeamClient) -> None:
    @app.event("app_mention")
    def handle_app_mention(event: dict, say) -> None:
        channel = event["channel"]
        thread_ts = event.get("thread_ts", event["ts"])
        text = event.get("text", "")
        session_id = f"{channel}:{thread_ts}"

        response = asyncio.run(client.query(session_id=session_id, user_id=channel, text=text))
        say(blocks=format_block_kit(response), thread_ts=thread_ts, text=response.summary)
```

- [ ] **Step 4: テストが通ることを確認**

Run: `uv run pytest tests/interfaces/slack_bot/test_app.py -v`
Expected: PASS(2 passed)

- [ ] **Step 5: `interfaces/slack_bot/main.py`を実装(手動起動用、ユニットテストなし)**

```python
# interfaces/slack_bot/main.py
import os

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from shared.config import load_config
from interfaces.slack_bot.app import register_handlers
from interfaces.slack_bot.client import AgentTeamClient


def main() -> None:
    config = load_config(os.environ.get("AGENT_SEARCH_CONFIG", "config/config.toml"))
    iface_config = config.interfaces["slack_bot"]
    bot_token = os.environ[iface_config.token_env]

    app = App(token=bot_token)
    client = AgentTeamClient(agent_team_endpoint=iface_config.agent_team_endpoint)
    register_handlers(app, client)

    if iface_config.mode == "socket":
        app_token = os.environ["SLACK_APP_TOKEN"]
        SocketModeHandler(app, app_token).start()
    else:
        app.start(port=int(os.environ.get("PORT", "3000")))


if __name__ == "__main__":
    main()
```

- [ ] **Step 6: コミット**

```bash
git add interfaces/slack_bot/app.py interfaces/slack_bot/main.py tests/interfaces/slack_bot/test_app.py
git commit -m "feat: add Slack Bot event handling and socket/http mode entrypoint"
```

---

## Task 18: Docker化(個別イメージ・docker-compose・統合イメージ)

**Files:**
- Create: `docker/Dockerfile.agent_team`
- Create: `docker/Dockerfile.slack_agent`
- Create: `docker/Dockerfile.slack_bot`
- Create: `docker-compose.yml`
- Create: `docker/Dockerfile.all-in-one`
- Create: `docker/supervisord.conf`

**Interfaces:**
- Consumes: `agent_team/main.py`(Task 14), `agents/slack/main.py`(Task 9), `interfaces/slack_bot/main.py`(Task 17)

- [ ] **Step 1: `docker/Dockerfile.agent_team`を作成**

```dockerfile
FROM python:3.11-slim
WORKDIR /app
RUN pip install --no-cache-dir uv
COPY pyproject.toml ./
COPY shared shared
COPY agents agents
COPY agent_team agent_team
COPY config config
COPY instructions instructions
RUN uv sync --no-dev
EXPOSE 8000
CMD ["uv", "run", "uvicorn", "agent_team.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
```

- [ ] **Step 2: `docker/Dockerfile.slack_agent`を作成**

```dockerfile
FROM python:3.11-slim
WORKDIR /app
RUN pip install --no-cache-dir uv
COPY pyproject.toml ./
COPY shared shared
COPY agents agents
COPY config config
COPY instructions instructions
RUN uv sync --no-dev
EXPOSE 8001
CMD ["uv", "run", "uvicorn", "agents.slack.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8001"]
```

- [ ] **Step 3: `docker/Dockerfile.slack_bot`を作成**

```dockerfile
FROM python:3.11-slim
WORKDIR /app
RUN pip install --no-cache-dir uv
COPY pyproject.toml ./
COPY shared shared
COPY interfaces interfaces
COPY config config
RUN uv sync --no-dev
CMD ["uv", "run", "python", "-m", "interfaces.slack_bot.main"]
```

- [ ] **Step 4: `docker-compose.yml`を作成(local検証用、個別プロセス構成)**

```yaml
services:
  agent_team:
    build:
      context: .
      dockerfile: docker/Dockerfile.agent_team
    ports:
      - "8000:8000"
    environment:
      - GOOGLE_API_KEY
      - GITHUB_TOKEN
      - config__agents__slack__endpoint=http://slack-agent:8001

  slack-agent:
    build:
      context: .
      dockerfile: docker/Dockerfile.slack_agent
    ports:
      - "8001:8001"
    environment:
      - GOOGLE_API_KEY
      - SLACK_USER_TOKEN

  slack-bot:
    build:
      context: .
      dockerfile: docker/Dockerfile.slack_bot
    depends_on:
      - agent_team
    environment:
      - SLACK_BOT_TOKEN
      - SLACK_APP_TOKEN
      - config__interfaces__slack_bot__agent_team_endpoint=http://agent_team:8000
```

- [ ] **Step 5: 個別イメージ構成の起動を手動確認**

Run: `docker compose build`
Expected: 3イメージ(agent_team, slack-agent, slack-bot)が正常にビルドされること

- [ ] **Step 6: `docker/supervisord.conf`を作成(統合イメージ用)**

```ini
[supervisord]
nodaemon=true

[program:agent_team]
command=uv run uvicorn agent_team.main:create_app --factory --host 0.0.0.0 --port 8000
directory=/app
autorestart=true

[program:slack_agent]
command=uv run uvicorn agents.slack.main:create_app --factory --host 0.0.0.0 --port 8001
directory=/app
autorestart=true

[program:slack_bot]
command=uv run python -m interfaces.slack_bot.main
directory=/app
autorestart=true
```

- [ ] **Step 7: `docker/Dockerfile.all-in-one`を作成**

```dockerfile
FROM python:3.11-slim
WORKDIR /app
RUN pip install --no-cache-dir uv supervisor
COPY pyproject.toml ./
COPY shared shared
COPY agents agents
COPY agent_team agent_team
COPY interfaces interfaces
COPY config config
COPY instructions instructions
COPY docker/supervisord.conf /etc/supervisor/conf.d/agent-search.conf
RUN uv sync --no-dev
EXPOSE 8000 8001
ENV config__agents__slack__endpoint=http://localhost:8001
ENV config__interfaces__slack_bot__agent_team_endpoint=http://localhost:8000
CMD ["supervisord", "-c", "/etc/supervisor/conf.d/agent-search.conf"]
```

- [ ] **Step 8: 統合イメージのビルドを手動確認**

Run: `docker build -f docker/Dockerfile.all-in-one -t agent-search:all-in-one .`
Expected: イメージが正常にビルドされること

- [ ] **Step 9: コミット**

```bash
git add docker docker-compose.yml
git commit -m "chore: add per-process and all-in-one Docker deployment configs"
```

---

## Task 19: 手動E2E検証

**Files:**
- なし(実施記録はコミットメッセージまたはPR説明に残す)

**Interfaces:**
- Consumes: Task 1〜18の全成果物

- [ ] **Step 1: 環境変数を準備**

`.env`に以下を設定(値は各自のトークンに置き換える):

```
GOOGLE_API_KEY=...
GITHUB_TOKEN=...
SLACK_BOT_TOKEN=xoxb-...
SLACK_APP_TOKEN=xapp-...
SLACK_USER_TOKEN=xoxp-...
```

- [ ] **Step 2: 個別プロセス構成でローカル起動**

Run: `docker compose up --build`
Expected: `agent_team`, `slack-agent`, `slack-bot`の3コンテナが起動し、ログにエラーが出ないこと

- [ ] **Step 3: SlackでBotにメンションして動作確認**

Slackワークスペースの対象チャンネルで`@agent-search GitHubでこのバグに関する情報を探して`のようにメンションする。
Expected: Botがスレッド内で返信し、GitHubの検索結果を含むBlock Kitメッセージが投稿されること

- [ ] **Step 4: 複数agentへの問い合わせを確認**

`@agent-search GitHubとSlack両方でこの件について調べて`のように両方のagentを跨ぐ質問を送る。
Expected: 両方の検索結果が1つの返信に統合されること

- [ ] **Step 5: 部分失敗時の挙動を確認**

`SLACK_USER_TOKEN`を一時的に無効な値に差し替えてSlack agentを再起動し、同様の質問を送る。
Expected: GitHubの結果は正常に返り、Slack検索の失敗が`:warning:`付きの注記としてメッセージに表示されること(Botが機能停止しないこと)

- [ ] **Step 6: 統合イメージでの起動を確認**

Run: `docker run --env-file .env -p 8000:8000 -p 8001:8001 agent-search:all-in-one`
Expected: 1コンテナで全プロセスが起動し、Step 3と同様にSlackから正常に応答が得られること

- [ ] **Step 7: 検証結果を記録してコミット**

```bash
git commit --allow-empty -m "docs: record manual end-to-end verification of agent-search core"
```
