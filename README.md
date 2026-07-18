# agent-search

Google ADK 上に構築されたマルチエージェント検索システム。ユーザーの質問を GitHub / Slack など複数の検索エージェントにルーティングし、結果を集約・要約して返す。各サービスは A2A (agent-to-agent, HTTP) プロトコルで通信し、独立してデプロイ可能。

## アーキテクチャ

```mermaid
flowchart TB
    subgraph slack_interface["interfaces/slack_bot"]
        SlackBot["Slack Bot\n(Slack Bolt)"]
    end

    subgraph orchestrator["agent_team (A2A server)"]
        Router["router_agent\nどのエージェントに問い合わせるか判定"]
        Search["search_agents へ並列問い合わせ\n(タイムアウト/エラーは個別に隔離)"]
        Summarizer["summarizer_agent\n結果を要約"]
        Router --> Search --> Summarizer

        subgraph github_agent["agents/github (in_process)"]
            GitHub["github_agent"]
            GitHubMCP["GitHub MCP Server"]
            GitHub --> GitHubMCP
        end

        subgraph slack_agent["agents/slack (in_process)"]
            Slack["slack_agent"]
            SlackAPI["Slack Web API\n(search.messages)"]
            Slack --> SlackAPI
        end

        Search --> GitHub
        Search --> Slack
    end

    SlackBot -- "A2A" --> orchestrator
```

デフォルトではagent_teamと両検索エージェントは同一プロセスで動作する(`mode = "in_process"`)。`config.toml`で`mode = "a2a"`に切り替えれば、任意のエージェントを独立したA2Aサーバーとして別プロセス/別コンテナで動かすこともできる。

### リクエストフロー（`agent_team/orchestrator.py::handle_query`）

1. **Route** — `router_agent` がクエリと利用可能なエージェントの説明を受け取り、問い合わせるエージェント名の JSON 配列を返す（空配列 = 該当エージェントなし、という正当な判定）。
2. **Fan out** — 選択されたエージェントへ並列に問い合わせる（`asyncio.gather`）。各エージェントは 20 秒でタイムアウトし、失敗・タイムアウト・不正な応答はエラー文字列として隔離され、他のエージェントや全体の処理を止めない。
3. **Summarize** — 集約結果とエラーを `summarizer_agent` に渡し、自然文の要約を生成する。
4. 最終的に `summary` / `results` / `errors` を持つ `AgentTeamResponse` を返す。

各エージェント（router / search / summarizer）は応答の末尾に ` ```json ` コードブロックを出力する契約になっており、`shared/parsing.py` がこれを抽出・検証する。

## 構成要素

| ディレクトリ | 役割 |
|---|---|
| `agent_team/` | オーケストレーター。A2A サーバーとして自身を公開し、ルーティング・並列検索・要約を行う |
| `agents/github/` | GitHub 検索エージェント（GitHub MCP Server 経由） |
| `agents/slack/` | Slack 検索エージェント（Slack Web API `search.messages` 経由） |
| `interfaces/slack_bot/` | Slack Bolt アプリ。`agent_team` を A2A 経由で呼び出し、結果を Block Kit で表示 |
| `shared/` | 設定ロード・セッションサービス・パース処理などの共有モジュール |

各検索エージェントは `config.toml` の `mode` によって `in_process`（`agent_team` に直接インポート）または `a2a`（独立した A2A サーバーとして起動し、リモート呼び出し）を切り替えられる。

### 新しい検索エージェントの追加

`agent_team` 側のコード変更は不要:
1. `agents/<name>/agent.py` に `build_<name>_agent(config, token, model)` を実装する。
2. `config.toml` に `[agents.<name>]` セクションを追加する。

`agent_team/agents_factory.py` が命名規約に従って `importlib` でビルダー関数を解決する。

## セットアップ

```bash
uv sync
```

必要な環境変数:

| 変数 | 用途 |
|---|---|
| `GOOGLE_API_KEY` | ADK の LLM 呼び出し（Vertex AI 利用時は別途認証） |
| `GITHUB_TOKEN` | `agents/github` の GitHub MCP 認証 |
| `SLACK_USER_TOKEN` | `agents/slack` の `search.messages` 呼び出し |
| `SLACK_BOT_TOKEN` | `interfaces/slack_bot` のボット認証 |
| `SLACK_APP_TOKEN` | `interfaces/slack_bot` の Socket Mode 接続 |

設定は `config/config.toml` から読み込む。パスは `AGENT_SEARCH_CONFIG` で上書き可能、個々の値は `config__<section>__<key>` 形式の環境変数で上書きできる（例: `config__llm__model=...`）。

## 実行方法

### ローカル

```bash
uv run uvicorn agent_team.main:create_app --factory --host 0.0.0.0 --port 8000
uv run python -m interfaces.slack_bot.main
```

### Docker Compose（プロセスごとにコンテナ分離）

```bash
docker compose up --build
```

### all-in-one Docker（supervisord で全プロセスを1コンテナに集約）

```bash
docker build -f docker/Dockerfile.all-in-one -t agent-search-all-in-one .
docker run --env-file .env -p 8000:8000 agent-search-all-in-one
```

## テスト

```bash
uv run pytest                                    # 全テスト
uv run pytest tests/agent_team/test_router.py    # 単一ファイル
```
