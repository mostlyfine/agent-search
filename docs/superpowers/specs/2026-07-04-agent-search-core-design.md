# agent-search: コア基盤設計(interface/agent teams/agent 3層アーキテクチャ)

## Context

Google Agent Development Kit (ADK) 2.0 を用いて、複数の検索対象(GitHub, Slack, Confluence, BigQuery, Jira, Notion など)を横断的に検索できるエージェントシステムを構築する。将来的な検索対象・利用インターフェースの追加を容易にするため、以下の3層構造を採用する。

- **interface層**: ユーザーとの窓口(Slack bot, MCP server, Web server)。local / Cloud Run / ECS のいずれでも動作する。検索ロジックには一切依存しない。
- **agent teams層**: interfaceからの依頼を受け、どのagentに検索を依頼するかをLLMで自律判断し、結果を集約してinterfaceに返す。自身では具体的な検索を行わない。
- **agent層**: 個別の検索対象(GitHub, Slackなど)に特化した検索処理を行う。他の検索対象の情報が必要な場合は、agent teams経由で他のagentに依頼する。

要求スコープは大きく、複数の独立したサブシステム(3種のinterface × 6種のagent)を含むため、今回はブレインストーミングにより以下のサブプロジェクトに分解して設計する。

**今回のスコープ**: 3層構造のコア基盤(通信プロトコル・設定/instructions方式・エラーハンドリング)を確立し、検証用の最小構成として **interface: Slack Bot、agent: GitHub・Slack の2種** を参照実装として作る。

**将来のスコープ(今回は対象外)**: MCP server / Web server interfaceの追加、Confluence / BigQuery / Jira / Notion agentの追加、GCS/S3セッションバックエンドの実装。いずれも今回確立するパターンを踏襲して個別スペックで追加する。

## 技術基盤

- 言語/フレームワーク: Python + `google-adk`(2.0 GA以降、`>=2.0,<3.0`を想定)
- パッケージ管理: `uv`(ADK公式ドキュメント/CLIが前提とするツール)
- リポジトリ構成: モノレポ

```
agent-search/
  interfaces/
    slack_bot/          # Slack Bolt for Python
  agent_team/           # ADK LlmAgent (router), to_a2a で常時公開
  agents/
    github/              # McpToolset 経由で GitHub 公式 MCP Server を利用
    slack/               # Slack SDK (search.messages) の直接呼び出し
  shared/
    config.py            # TOML + 環境変数オーバーライドの設定ローダー
    schemas.py           # AgentTeamResponse / SearchResult (Pydantic)
    a2a_client.py         # agent team / agent 呼び出し共通処理
  config/
    config.toml
  instructions/
    github.md
    slack.md
  tests/
```

## アーキテクチャ・レイヤー構成

### 役割分担

- **interface (Slack Bot)**: Slackイベントを受信し、`AgentTeamClient`(A2Aクライアント)経由でagent teamに問い合わせるだけ。検索ロジック・agent一覧を一切知らない。
- **agent teams**: ADKの`LlmAgent`をrootとし、`to_a2a`で常時A2Aサーバーとして公開。登録されたagent群をTOML設定の`mode`に従い、`AgentTool`(in_process)またはリモートA2A呼び出し(a2a)としてツール登録。ユーザークエリに応じてLLMが呼び出すagent(複数可)を自律判断し、結果を`AgentTeamResponse`に集約する。
- **agent (GitHub / Slack)**: それぞれ単一の検索対象に特化した`LlmAgent`。
  - GitHub agent: `McpToolset`経由で公式GitHub MCP Serverのcode/issue/PR検索ツールを利用。
  - Slack agent: 公式MCPが提供する検索機能では不十分なため、Slack SDKの`search.messages`を叩くカスタムFunctionToolを実装。
  - 他agentから直接呼ばれることはなく、常にagent team経由で連携する。

### 通信方式

- **interface ⇔ agent teams**: 常にA2A(HTTP)経由。agent teamsは常に独立プロセスとして起動し、`to_a2a`でA2Aサーバー化する。localでも`http://localhost:<port>`に接続するため、実行環境(local/Cloud Run/ECS)によらずinterfaceの実装は変わらない。
- **agent teams ⇔ agent**: TOML設定の`mode`によりハイブリッドに切り替える。
  - `mode = "in_process"`: 同一プロセス内で`AgentTool(agent_instance)`として直接ツール登録(例: GitHub agent)。
  - `mode = "a2a"`: `to_a2a`で公開された独立プロセスのagentに対し、ADKのA2Aクライアント経由でリモート呼び出し(例: Slack agent)。

検証時のプロセス構成: Slack Bot(1プロセス)→ A2A → Agent Team(1プロセス、GitHub agentをin-process内包)→ A2A → Slack Agent(1プロセス、独立起動)、の3プロセス構成とし、疎結合性(個別デプロイ・個別利用が可能なこと)を実証する。

### 拡張方法

新規agent/interfaceは、`agents/<name>/`または`interfaces/<name>/`ディレクトリを追加し、`config/config.toml`にエントリを追記するだけで、既存コードを変更せずに追加できる構造とする。

## 設定・instructions

### 設定ファイル

全設定(interfaces / agent_team / agents)を単一ファイル `config/config.toml` にまとめる。環境差分(local / Cloud Run / ECS)は環境変数オーバーライドで吸収する。ファイル自体はlocal向けデフォルト値を保持し、本番環境では `config__<section>__<key>` 形式の環境変数(例: `config__session__backend=database`)でTOMLの値を上書きする。

```toml
[llm]
model = "gemini-flash-latest"
use_vertex_ai = false          # true で Vertex AI 経由(ADC認証)に切替

[session]
backend = "in_memory"          # "database" (SQLite/PostgreSQL) も選択可
# db_url_env = "SESSION_DB_URL"

[agent_team]
host = "0.0.0.0"
port = 8000                     # to_a2a で公開する自身のリッスンポート

[interfaces.slack_bot]
mode = "socket"                 # local向け。Cloud Run/ECSでは "http"
token_env = "SLACK_BOT_TOKEN"
agent_team_endpoint = "http://localhost:8000"   # agent_team.host/portへの接続先

[agents.github]
mode = "in_process"
token_env = "GITHUB_TOKEN"
instruction_path = "instructions/github.md"   # 省略時は内蔵デフォルト

[agents.slack]
mode = "a2a"
host = "0.0.0.0"
port = 8001                     # 自身が to_a2a で公開するリッスンポート(mode=a2aの場合のみ使用)
endpoint = "http://slack-agent:8001"           # agent_teamがこのagentに接続する際の接続先
token_env = "SLACK_USER_TOKEN"
instruction_path = "instructions/slack.md"
```

- `shared/config.py`がTOML読み込み+環境変数オーバーライドのマージを行い、単一の設定オブジェクトを構築する。interface/agent team/agentの各エントリポイントはこの設定ローダーを共通利用する。
- `agent_team_endpoint`や`agents.<name>.endpoint`のような接続先URLは、デプロイトポロジー(docker-composeのサービス名 / 統合イメージ内の`localhost` / Cloud Run・ECSでの公開URL)によって値が変わる。TOML内はdocker-compose構成でのデフォルト値とし、統合イメージ構成やCloud Run/ECSでは環境変数オーバーライド(`config__agents__slack__endpoint=http://localhost:8001`等)で実環境に合わせた値に差し替える。
- セッションバックエンドは今回`in_memory`と`database`(SQLite/PostgreSQL、ADK標準の`DatabaseSessionService`)のみ実装する。GCS/S3バックエンドはADKの`BaseSessionService`を自前実装すれば`backend`値を追加するだけで拡張できる構造とし、今回は未実装(将来スコープ)。

### instructions

各agent/agent teamはコード内蔵のデフォルトinstructionを持つ。`instruction_path`をTOMLで指定した場合、そのテキストファイル(Markdown)の内容でinstructionを上書きする。環境ごとに異なるinstructionを別ファイルで管理・レビューできる。

### 認証情報

GitHub PAT、Slack Tokenなどの秘密情報はTOMLに直接書かず、`token_env`で環境変数名のみを指定する。実値は実行環境の環境変数から取得する(local: `.env`、Cloud Run: Secret Manager統合、ECS: Secrets Manager統合)。TOML自体はコミット対象としても安全な状態を保つ。

## データ契約

`shared/schemas.py`にPydanticモデルとして定義し、agent teams ⇔ interface間の応答形式を統一する。将来追加されるWeb server / MCP server interfaceも同じ契約を消費するだけでよい。

```python
class SearchResult(BaseModel):
    source: str        # "github" | "slack" | ...
    title: str
    url: str
    snippet: str

class AgentTeamResponse(BaseModel):
    summary: str                # LLMによる要約
    results: list[SearchResult] # 各agentからの検索結果
    errors: list[str]           # 部分失敗時の理由 (例: "slack: timeout")
```

Slack Botはこの構造化データを受け取り、Slack Block Kit形式に整形して投稿する。

## エラーハンドリング

- agent teamsは各agent呼び出しをタイムアウト付きで実行する。一部のagentが失敗/タイムアウトしても、成功したagentの結果のみを`results`に格納し、失敗理由を`errors`に記録して部分的な回答を返す(全体を失敗にしない)。
- MCP接続失敗(GitHub MCP Serverダウン等)はagent起動時のヘルスチェックで検知し、agent teamは該当agentを一時的に利用不可としてスキップする。

## セッション管理

Slack上の会話セッション(ADK Session)はSlackスレッド単位で継続する(`session_id = f"{channel_id}:{thread_ts}"`)。同一スレッド内の発言は会話履歴を保持した同一セッションとして扱い、新規スレッド/DMは新規セッションとする。バックエンドは前述の`in_memory`/`database`をconfigで切替える。

## LLM接続

`config.toml`の`[llm]`セクションで`use_vertex_ai`を切替える。local検証では`use_vertex_ai = false`でGemini API Key(`GOOGLE_API_KEY`環境変数)を使用し、GCP上の本番環境では`use_vertex_ai = true`でVertex AI(ADC認証)を使用する。

## デプロイ

各プロセス(Slack Bot / Agent Team / Slack Agent)は個別にビルド可能なDockerイメージとする。GitHub agentは`mode=in_process`のためAgent Teamイメージに内包され、個別イメージは不要。これに加えて、単一コンテナで全プロセスを起動できる統合イメージも提供する。

- **個別イメージ構成**(疎結合性の実証・本番でのスケール調整用)
  - **local**: `docker-compose`で3プロセス(Slack Bot, Agent Team, Slack Agent)を一括起動。Slack Botは`mode=socket`。
  - **Cloud Run**: 各プロセスをDockerfileベースで個別サービスとしてデプロイ(`gcloud run deploy`、またはADKの`adk deploy cloud_run`を活用)。Slack Botは`mode=http`。
  - **ECS**: 同一Dockerイメージ群をタスク定義に載せFargate等で起動。環境変数でconfigをオーバーライドする。
- **統合イメージ構成**(小規模・単一コンテナ運用向け)
  - `Dockerfile.all-in-one`で全コード(interfaces/agent_team/agents/shared/config/instructions)を1イメージに含め、`supervisord`などのプロセスマネージャでコンテナ起動時にAgent Team(A2Aサーバー)・Slack Agent(A2Aサーバー)・Slack Bot(interface)の3プロセスを同時起動する。
  - config.tomlの`mode`設定(in_process/a2a)はそのまま活かせるが、同一コンテナ内でプロセス間通信を行うため、`agents.slack.endpoint`や`interfaces.slack_bot.agent_team_endpoint`は環境変数オーバーライドで`http://localhost:<port>`に差し替える(docker-compose構成のサービス名ホストは統合イメージでは名前解決できないため)。
  - `docker run agent-search:all-in-one`のように1コンテナ・1コマンドで起動でき、local検証やCloud Run/ECSでの単一サービス運用の選択肢として利用する。

## テスト方針

TDD(Red-Green-Refactor)に従い、単体テスト(モック中心)を実装する。実API(GitHub/Slack/Gemini)を使った動作確認はlocalでの手動実行に留め、CIには含めない。

- `tests/agents/github/`: `McpToolset`をモックし、ツール呼び出し・結果整形を検証
- `tests/agents/slack/`: Slack SDK呼び出しをモックし、`search.messages`ラッパーを検証
- `tests/agent_team/`: LLMルーティング判断はモック(固定レスポンス)し、`mode=in_process`/`mode=a2a`両方の集約ロジック・部分失敗ハンドリングを検証
- `tests/interfaces/slack_bot/`: A2Aクライアント呼び出しをモックし、`AgentTeamResponse`→Block Kit変換を検証
- `tests/shared/config/`: TOML読み込み+環境変数オーバーライドのマージロジックを検証

## 参考情報

- Google ADK 2.0はGA版が2026年4月頃にリリース済み(現行は2.3.0系)。Flexible Execution Graphs / Native Inter-Agent Routing等の新機能を持つが、本設計は現行ドキュメントで確認できる`sub_agents`/`AgentTool`/`to_a2a`/`McpToolset`/`SessionService`の各APIに基づく。
  - https://pypi.org/project/google-adk/
  - https://github.com/google/adk-python/releases
  - https://github.com/google/adk-docs

## 未決事項・将来スコープ

- MCP server / Web server interfaceの追加(今回のSlack Bot実装パターンを踏襲)
- Confluence / BigQuery / Jira / Notion agentの追加(今回のGitHub/Slack agent実装パターンを踏襲)
- セッションバックエンドのGCS/S3対応(`BaseSessionService`の自前実装)
- 実APIを用いた統合テスト・CI組み込みの要否
