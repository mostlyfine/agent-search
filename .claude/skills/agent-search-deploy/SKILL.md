---
name: agent-search-deploy
description: agent-search リポジトリのデプロイ/セットアップ/起動作業を行うためのスキル。「デプロイして」「セットアップして」「起動して」「docker-composeで立ち上げて」「本番環境に導入したい」「ローカルで動かして」「Dockerでビルドして」など、このリポジトリを動かす・配置するという依頼があれば必ず使うこと。必須環境変数の確認、config.toml の設定、3つの起動方式(ローカル / docker-compose / all-in-one Docker)の手順、起動後の疎通確認、トラブルシューティングをカバーする。
---

# agent-search デプロイ/セットアップ

agent-search は3つのプロセスで構成される(用途に応じて起動対象を選ぶ):

- **agent_team**: エージェントのオーケストレーター本体。`agent_team/main.py` (port 8000)
- **slack-agent**: Slack操作を担当するA2Aエージェント。`agents/slack` (port 8001)
- **slack-bot**: Slackイベントを受け付けるBot本体。`interfaces/slack_bot`

どの方式で起動する場合も、まず必須環境変数の確認から始める。

## 1. 必須環境変数の確認

以下の5つが起動対象のプロセスに応じて必要になる。

| 変数名 | 用途 | 必要なプロセス |
|---|---|---|
| `GOOGLE_API_KEY` | LLM (Gemini) 呼び出し | agent_team, slack-agent |
| `GITHUB_TOKEN` | GitHubエージェントのAPI認証 | agent_team (agents/github) |
| `SLACK_USER_TOKEN` | Slack操作(検索等)のユーザートークン | slack-agent |
| `SLACK_BOT_TOKEN` | Slack Bot認証 | slack-bot |
| `SLACK_APP_TOKEN` | Slack Socket Mode接続 | slack-bot |

同梱の `scripts/check_env.sh` を実行し、不足がないか確認する:

```bash
bash .claude/skills/agent-search-deploy/scripts/check_env.sh
```

未設定の変数がある場合はここで止め、ユーザーに値の提供を求める。値を代わりに生成したり推測したりしない。

## 2. 設定ファイル (`config/config.toml`)

`shared/config.py` の `load_config()` が起動時に読み込む。セクションは `llm` / `session` / `agent_team` / `interfaces.slack_bot` / `agents.<name>`。

環境変数で個別に上書きできる仕組みがある(`config__` プレフィックス + `__` 区切りでネストを表現、例: `config__agents__slack__endpoint=http://slack-agent:8001` は `[agents.slack] endpoint` を上書きする)。docker-compose.yml や Dockerfile.all-in-one はこの仕組みでサービス間のエンドポイントを配線している。単純にポート番号やモデル名を変えたいだけなら `config/config.toml` を直接編集する方が分かりやすい。

## 3. 起動方式の選択

用途に応じて3方式のどれを使うか、ユーザーに確認するか文脈から判断する:

- 開発中でコードを頻繁に変更する → **ローカル**
- 本番相当だがサービスごとにスケール/再起動を分けたい → **docker-compose**
- 単一ホストに手早くまとめてデプロイしたい → **all-in-one Docker**

### 3-1. ローカル開発 (uv)

```bash
uv sync
uv run pytest  # 疎通確認を兼ねる
```

各プロセスは個別ターミナル/バックグラウンドで起動する:

```bash
uv run uvicorn agent_team.main:create_app --factory --host 0.0.0.0 --port 8000
uv run uvicorn agents.slack.main:create_app --factory --host 0.0.0.0 --port 8001
uv run python -m interfaces.slack_bot.main
```

`config/config.toml` の `agent_team_endpoint` / `agents.slack.endpoint` はデフォルトで `localhost` を指しているため、ローカルではオーバーライド不要。

### 3-2. docker-compose(プロセス分割)

`docker-compose.yml` は agent_team / slack-agent / slack-bot の3サービスを個別コンテナで起動し、`config__` 環境変数でコンテナ間のエンドポイント(`http://slack-agent:8001` 等)を配線済み。

```bash
export GOOGLE_API_KEY=... GITHUB_TOKEN=... SLACK_USER_TOKEN=... SLACK_BOT_TOKEN=... SLACK_APP_TOKEN=...
docker compose up --build
```

サービス単位でログ確認・再起動ができる(`docker compose logs -f slack-bot` など)。

### 3-3. all-in-one Docker(単一コンテナ + supervisord)

`docker/Dockerfile.all-in-one` は3プロセスを1イメージにまとめ、`docker/supervisord.conf` で管理する。エンドポイントは `localhost` 決め打ちでビルドされている(`ENV config__agents__slack__endpoint=http://localhost:8001` 等)。

```bash
docker build -f docker/Dockerfile.all-in-one -t agent-search .
docker run -p 8000:8000 -p 8001:8001 \
  -e GOOGLE_API_KEY -e GITHUB_TOKEN -e SLACK_USER_TOKEN -e SLACK_BOT_TOKEN -e SLACK_APP_TOKEN \
  agent-search
```

supervisordが3プロセスを自動再起動する(`autorestart=true`)ため、1プロセスが落ちても他は継続する。

## 4. 起動後の疎通確認

- `uv run pytest`(ローカル)でユニットテストが通ることをまず確認する
- agent_team / slack-agent はuvicornなので起動ログに `Uvicorn running on http://0.0.0.0:8000` 等が出ることを確認
- slack-bot はSocket Mode接続ログ(`⚡️ Bolt app is running!` 相当)が出ることを確認
- docker-compose / all-in-one の場合は `docker compose ps` や `docker ps` でコンテナがrunning状態かも確認する

作業完了を報告する前に、必ずこれらのログまたはテスト結果を実際に確認すること(推測で「起動できました」と言わない)。

## 5. トラブルシューティング

- **ポート競合(8000/8001)**: 既存プロセスが同ポートを使用していないか `lsof -i :8000` 等で確認
- **トークン未設定エラーで起動直後に落ちる**: `scripts/check_env.sh` を再実行し、該当プロセスに必要な変数が渡っているか確認(docker-composeの場合は該当サービスの `environment:` に列挙されているか)
- **`config__` オーバーライドが効かない**: キー名は小文字化・`__` 区切りでネストする仕様(`shared/config.py` の `load_config`)。タイポやセクション名の誤り(`agents.slack` を `agents.slack_agent` と書く等)がないか確認
- **エンドポイント不一致**: ローカルでは `localhost`、docker-composeではサービス名(`slack-agent` 等)、all-in-oneでは `localhost` がそれぞれ正しいホスト名。方式を跨いで設定を使い回すと接続エラーになる
