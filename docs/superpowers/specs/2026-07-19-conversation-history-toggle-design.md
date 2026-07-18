# 会話履歴のon/off切り替え機能 設計 (Stage 1)

## 背景・スコープ

`agent_team/server.py::AgentTeamAgent._run_async_impl` は、同一Slackスレッド内の会話履歴(`ctx.session.events`、直近20イベント・各500文字まで)を `_format_history` で組み立て、現在のクエリに `Conversation so far: ...` として前置してから `handle_query` に渡している。この挙動は現在常時ONで、設定で無効化する手段がない。

本設計は、この既存の同一スレッド内履歴の再利用を **設定でon/off切り替え可能にする** ことのみをスコープとする(Stage 1)。

スレッドをまたいだ長期記憶(過去の別会話・別スレッドの内容を新しい会話でも参照できるようにする機能、Stage 2)は、ストレージ設計・検索方式・プライバシー範囲など別途の論点が多いため、本設計の対象外とし、別の新規設計セッションで扱う。

## アーキテクチャ

会話履歴の組み立ては `AgentTeamAgent._run_async_impl` の1箇所でのみ発生する。ここに `history_enabled: bool` フラグを持たせ、`False` の場合は `_format_history` の呼び出しをスキップして `query` をそのまま使う。ON/OFFの分岐点はこの1箇所のみで、router → 各検索エージェント → summarizer という既存のフローには手を入れない。

フラグの出所は `config/config.toml` の新設セクション `[agent_team.history]`(`enabled = true` がデフォルトで、既存の常時ON挙動を後方互換で維持する)。`agent_team/main.py` が `AgentTeamAgent` 構築時にこの値を渡す。

## 設定スキーマ

`shared/config.py` に新モデルを追加し、`AgentTeamServerConfig` に組み込む:

```python
class ConversationHistoryConfig(BaseModel):
    enabled: bool = True


class AgentTeamServerConfig(BaseModel):
    host: str = "localhost"
    port: int = 8000
    history: ConversationHistoryConfig = ConversationHistoryConfig()
```

`config/config.toml` 側:

```toml
[agent_team]
host = "agent_team"
port = 8000

[agent_team.history]
enabled = true
```

既存の `config__` オーバーライド機構(`_set_nested`、小文字化+`__`区切り)にそのまま乗るため、`config__agent_team__history__enabled=false` で環境変数からも無効化できる。`ConversationHistoryConfig` を独立モデルにしておくことで、将来Stage 2で `max_events` や `retention_days` 等を追加する際も、この専用の置き場所に足すだけで済む。

## コード変更(データフロー)

**`agent_team/server.py`**: `AgentTeamAgent` に `history_enabled: bool = True` フィールドを追加(既存の `SkipValidation` 系フィールドと異なりplain boolなのでpydanticのデフォルトバリデーションで問題ない)。`_run_async_impl` を以下のように変更する:

```python
async def _run_async_impl(self, ctx: InvocationContext):
    query = extract_text(ctx.user_content)

    if self.history_enabled:
        history = _format_history(ctx, current_query=query)
        if history:
            query = f"Conversation so far:\n{history}\n\nCurrent question: {query}"

    response = await handle_query(...)
    ...
```

`_format_history` 自体には手を入れない(呼ぶか呼ばないかだけを分岐する)。

**`agent_team/main.py`**: `AgentTeamAgent(...)` 構築時に `history_enabled=config.agent_team.history.enabled` を渡す1行を追加する。

変更ファイルは `shared/config.py` / `agent_team/server.py` / `agent_team/main.py` の3つ(+テスト)。`config/config.toml` にはデフォルト値と一致する明示的な `[agent_team.history]` セクションを追記して可視化する。

## エラーハンドリング

新たな失敗モードは増えない。`history_enabled` はプレーンなboolで、`ConversationHistoryConfig` はデフォルト値を持つため、`[agent_team.history]` セクション自体が `config.toml` に存在しなくても `AppConfig.model_validate` は現状どおり成功する(後方互換)。`_format_history` を呼ぶかどうかの分岐のみなので、`_format_history` 内の既存の防御的な実装はそのまま維持し、新規の防御コードは追加しない。

## テスト方針(TDD: Red → Green)

**`tests/shared/test_config.py`**: `[agent_team.history] enabled = false` を含むTOMLをロードして `config.agent_team.history.enabled is False` になることを確認するテストを追加。

**`tests/shared/test_default_config.py`**: セクション省略時に `history.enabled` がデフォルト `True` になることを確認するテストを追加。

**`tests/agent_team/test_server.py`**: 既存の `_make_team_agent()` ヘルパーに `history_enabled` を渡せるようにし、以下を追加する:
- `history_enabled=False` のとき、`ctx.session.events` に履歴があっても `handle_query` に渡る `query` が履歴なしの元のテキストのままであることを確認するテスト。
- 既存2件(履歴あり/現在ターン除外)は `history_enabled` のデフォルト(`True`)のままパスすることを確認し、回帰がないことを担保する。

## Stage 2 (対象外・将来課題)

スレッドをまたいだ長期記憶については、以下を今後の設計セッションで検討する:
- ストレージ設計(既存の `SessionConfig` の `in_memory`/`database`/`gcs` バックエンドを流用するか、専用ストアを設けるか)
- 検索方式(直近優先か、セマンティック検索か)
- スコープ(ユーザー単位・チャンネル単位・全体共有のいずれで記憶を分離するか)
- プライバシー・保持期間の扱い
