# 会話履歴on/off切り替え Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 同一Slackスレッド内の会話履歴を次のクエリに前置する既存機能(`agent_team/server.py::AgentTeamAgent._run_async_impl`)を、`config/config.toml` から on/off 切り替え可能にする。

**Architecture:** `AgentTeamAgent` に `history_enabled: bool` フィールドを追加し、`_run_async_impl` 内で `_format_history` を呼ぶかどうかをこのフラグで分岐する。フラグの値は新設の `ConversationHistoryConfig`(`shared/config.py`、`[agent_team.history]` セクション)から `agent_team/main.py` が読み取り、`AgentTeamAgent` 構築時に渡す。

**Tech Stack:** Python, pydantic (`shared/config.py` の `AppConfig` 系モデル), pytest。

## Global Constraints

- 設定の環境変数オーバーライドは既存の `config__<section>__<key>` 規約(小文字化 + `__` 区切り、`shared/config.py::_set_nested`)にそのまま乗ること。新しい特別扱いのオーバーライド経路を作らない。
- デフォルト値は `enabled = true`(既存の常時ON挙動を後方互換で維持)。
- `_format_history` 関数自体のロジックは変更しない。呼ぶか呼ばないかの分岐のみを追加する。
- 3タスクとも独立してテスト可能な単位で実装し、各タスクの最後に該当テストが green になった状態でコミットする。

---

### Task 1: 設定スキーマに `ConversationHistoryConfig` を追加

**Files:**
- Modify: `shared/config.py:23-29`
- Modify: `config/config.toml:8-14`
- Test: `tests/shared/test_config.py`
- Test: `tests/shared/test_default_config.py`

**Interfaces:**
- Produces: `shared.config.ConversationHistoryConfig`(`enabled: bool = True` の1フィールド)、および `AgentTeamServerConfig.history: ConversationHistoryConfig`。Task 2/3 はこの `config.agent_team.history.enabled: bool` を読み取る。

- [ ] **Step 1: 失敗するテストを書く(`tests/shared/test_config.py`)**

`BASE_TOML` の直後、既存のテスト関数群の末尾に以下を追加する:

```python
def test_agent_team_history_defaults_to_enabled(tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(BASE_TOML, encoding="utf-8")

    config = load_config(config_file, env={})

    assert config.agent_team.history.enabled is True


def test_agent_team_history_can_be_disabled_via_toml(tmp_path):
    toml_with_history_disabled = BASE_TOML + "\n[agent_team.history]\nenabled = false\n"
    config_file = tmp_path / "config.toml"
    config_file.write_text(toml_with_history_disabled, encoding="utf-8")

    config = load_config(config_file, env={})

    assert config.agent_team.history.enabled is False


def test_agent_team_history_can_be_disabled_via_env_override(tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(BASE_TOML, encoding="utf-8")

    config = load_config(
        config_file,
        env={"config__agent_team__history__enabled": "false"},
    )

    assert config.agent_team.history.enabled is False
```

**`tests/shared/test_default_config.py`** の末尾に以下を追加する:

```python
def test_default_config_history_enabled_by_default():
    config = load_config(CONFIG_PATH, env={})

    assert config.agent_team.history.enabled is True
```

- [ ] **Step 2: テストを実行し失敗を確認する**

Run: `uv run pytest tests/shared/test_config.py tests/shared/test_default_config.py -v`
Expected: 追加した4件が `AttributeError: 'AgentTeamServerConfig' object has no attribute 'history'` 相当で FAIL。既存テストは PASS のまま。

- [ ] **Step 3: `shared/config.py` に `ConversationHistoryConfig` を追加する**

`shared/config.py` の `SessionConfig` クラス定義(23行目 `gcs_prefix: str = "agent-search-sessions"` の直後)と `AgentTeamServerConfig` の間に以下を挿入する:

```python
class ConversationHistoryConfig(BaseModel):
    enabled: bool = True
```

続けて `AgentTeamServerConfig` を以下のように変更する(`port: int = 8000` の直後に `history` フィールドを追加):

```python
class AgentTeamServerConfig(BaseModel):
    # Externally reachable hostname advertised in the A2A agent card
    # (the bind address is uvicorn's --host, not this field).
    host: str = "localhost"
    port: int = 8000
    history: ConversationHistoryConfig = ConversationHistoryConfig()
```

- [ ] **Step 4: `config/config.toml` にデフォルト値を明示する**

`config/config.toml` の `[agent_team]` セクション(`port = 8000` の行)の直後に空行を挟んで以下を追加する:

```toml
[agent_team.history]
enabled = true
```

- [ ] **Step 5: テストを実行し成功を確認する**

Run: `uv run pytest tests/shared/test_config.py tests/shared/test_default_config.py -v`
Expected: 全件 PASS。

- [ ] **Step 6: コミット**

```bash
git add shared/config.py config/config.toml tests/shared/test_config.py tests/shared/test_default_config.py
git commit -m "feat(config): add agent_team.history.enabled toggle for conversation history"
```

---

### Task 2: `AgentTeamAgent` に `history_enabled` フラグを配線する

**Files:**
- Modify: `agent_team/server.py:40-81`
- Test: `tests/agent_team/test_server.py`

**Interfaces:**
- Consumes: なし(Task 1のconfig変更には依存しない。フィールドはコンストラクタ引数として直接渡される)。
- Produces: `AgentTeamAgent(..., history_enabled: bool = True)`。Task 3 はこのキーワード引数名 `history_enabled` を使って構築する。

- [ ] **Step 1: 失敗するテストを書く(`tests/agent_team/test_server.py`)**

既存の `_make_team_agent()` ヘルパー(1-17行目)を以下に置き換える:

```python
def _make_team_agent(history_enabled: bool = True):
    return AgentTeamAgent(
        name="agent_team",
        router_agent=MagicMock(),
        summarizer_agent=MagicMock(),
        search_agents={"github": MagicMock()},
        agent_sources={"github": "github"},
        session_service=MagicMock(),
        history_enabled=history_enabled,
    )
```

ファイル末尾に以下のテストを追加する:

```python
async def test_agent_team_agent_skips_history_when_disabled():
    team_agent = _make_team_agent(history_enabled=False)
    fake_response = AgentTeamResponse(summary="done", results=[], errors=[])
    ctx = _make_ctx(
        "tell me more about that",
        history_events=[
            _make_event("user", "search auth errors on GitHub"),
            _make_event("model", "found issue #42"),
        ],
    )

    with patch("agent_team.server.handle_query", new=AsyncMock(return_value=fake_response)) as mock_handle_query:
        [event async for event in team_agent._run_async_impl(ctx)]

    assert mock_handle_query.call_args.kwargs["query"] == "tell me more about that"
```

- [ ] **Step 2: テストを実行し失敗を確認する**

Run: `uv run pytest tests/agent_team/test_server.py -v`
Expected: `test_agent_team_agent_skips_history_when_disabled` が `TypeError: AgentTeamAgent() got an unexpected keyword argument 'history_enabled'` で FAIL。既存3件も `_make_team_agent()` 呼び出し経由で同様に FAIL する。

- [ ] **Step 3: `agent_team/server.py` を実装する**

`AgentTeamAgent` クラス定義(`agent_team/server.py:53-57`)を以下のように変更し、`history_enabled` フィールドを追加する:

```python
    model_config = ConfigDict(arbitrary_types_allowed=True)

    router_agent: SkipValidation[BaseAgent]
    summarizer_agent: SkipValidation[BaseAgent]
    search_agents: dict[str, SkipValidation[BaseAgent]]
    agent_sources: dict[str, str]
    session_service: SkipValidation[BaseSessionService]
    history_enabled: bool = True
```

`_run_async_impl`(`agent_team/server.py:59-66`)を以下のように変更する:

```python
    async def _run_async_impl(self, ctx: InvocationContext):
        query = extract_text(ctx.user_content)

        if self.history_enabled:
            history = _format_history(ctx, current_query=query)
            if history:
                query = (
                    f"Conversation so far:\n{history}\n\nCurrent question: {query}"
                )
```

(以降の `response = await handle_query(...)` 以下は変更しない。)

- [ ] **Step 4: テストを実行し成功を確認する**

Run: `uv run pytest tests/agent_team/test_server.py -v`
Expected: 全件(既存3件 + 新規1件)PASS。

- [ ] **Step 5: コミット**

```bash
git add agent_team/server.py tests/agent_team/test_server.py
git commit -m "feat(agent_team): add history_enabled toggle to AgentTeamAgent"
```

---

### Task 3: `agent_team/main.py` で config から `history_enabled` を配線する

**Files:**
- Modify: `agent_team/main.py:67-74`
- Test: `tests/agent_team/test_main.py`

**Interfaces:**
- Consumes: `config.agent_team.history.enabled: bool`(Task 1)、`AgentTeamAgent(..., history_enabled: bool = True)`(Task 2)。

- [ ] **Step 1: 失敗するテストを書く(`tests/agent_team/test_main.py`)**

既存の `test_create_app_wires_all_dependencies` 関数の末尾(`assert app == "asgi-app"` の直後)に以下を追加する:

```python
    _, team_kwargs = mock_team_agent_cls.call_args
    assert team_kwargs["history_enabled"] is True
```

ファイル末尾に以下のテストを追加する:

```python
def test_create_app_wires_history_enabled_flag_when_disabled_in_config(monkeypatch, tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(
        CONFIG_TOML + "\n[agent_team.history]\nenabled = false\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("AGENT_SEARCH_CONFIG", str(config_file))
    monkeypatch.setenv("GITHUB_TOKEN", "ghp-test-token")
    monkeypatch.delenv("GOOGLE_GENAI_USE_VERTEXAI", raising=False)

    with patch("agent_team.main.build_agent") as mock_build_agent, \
         patch("agent_team.main.build_router_agent"), \
         patch("agent_team.main.build_summarizer_agent"), \
         patch("agent_team.main.AgentTeamAgent") as mock_team_agent_cls, \
         patch("agent_team.main.Runner"), \
         patch("agent_team.main.to_a2a") as mock_to_a2a:
        mock_build_agent.return_value = MagicMock(description="Searches GitHub.")
        mock_to_a2a.return_value = "asgi-app"

        create_app()

    _, team_kwargs = mock_team_agent_cls.call_args
    assert team_kwargs["history_enabled"] is False
```

- [ ] **Step 2: テストを実行し失敗を確認する**

Run: `uv run pytest tests/agent_team/test_main.py -v`
Expected: 追加した2件が `KeyError: 'history_enabled'` で FAIL。既存テストは PASS のまま。

- [ ] **Step 3: `agent_team/main.py` を実装する**

`create_app()` 内の `AgentTeamAgent(...)` 構築部分(`agent_team/main.py:67-74`)を以下のように変更する:

```python
    team_agent = AgentTeamAgent(
        name="agent_team",
        router_agent=build_router_agent(agent_descriptions, model=config.llm.model),
        summarizer_agent=build_summarizer_agent(model=config.llm.model),
        search_agents=search_agents,
        agent_sources=agent_sources,
        session_service=session_service,
        history_enabled=config.agent_team.history.enabled,
    )
```

- [ ] **Step 4: テストを実行し成功を確認する**

Run: `uv run pytest tests/agent_team/test_main.py -v`
Expected: 全件 PASS。

- [ ] **Step 5: 全体テストスイートを実行し回帰がないことを確認する**

Run: `uv run pytest`
Expected: 全件 PASS(既存テスト含め回帰なし)。

- [ ] **Step 6: コミット**

```bash
git add agent_team/main.py tests/agent_team/test_main.py
git commit -m "feat(agent_team): wire agent_team.history.enabled config into AgentTeamAgent"
```
