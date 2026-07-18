# terraform/gcp

`docker/Dockerfile.all-in-one`でビルドしたagent-searchの単一イメージを、1つのCloud Run v2サービスとしてデプロイするTerraform構成。Agent Team / Slack Agent / Slack Botの3プロセスは`supervisord`により同一コンテナ内で起動され、プロセス間通信はイメージに焼き込まれた`localhost`固定設定にそのまま依存する(このTerraformは追加の環境変数でその設定を上書きしない)。

公式モジュール[`GoogleCloudPlatform/cloud-run/google//modules/v2`](https://registry.terraform.io/modules/GoogleCloudPlatform/cloud-run/google/latest/submodules/v2)を使用。stateはGCSに保存する。

## スコープ外

- コンテナイメージのビルド・push(`docker build -f docker/Dockerfile.all-in-one` → Artifact Registryへpushは別途行う)
- MCPサーバーとしての公開(将来対応)
- Secret Managerへの実シークレット値の投入(このTerraformはシークレットIDを参照するのみ)

## 前提条件

1. Terraform stateを保存するGCSバケットが事前に存在すること(バージョニング推奨)。
2. 以下のSecret Managerシークレットが事前に作成済みであること(値の投入も含む):
   ```bash
   gcloud secrets create github-token --replication-policy=automatic
   printf '%s' "$GITHUB_TOKEN" | gcloud secrets versions add github-token --data-file=-
   # slack-user-token, slack-bot-token も同様に作成
   ```
3. `docker/Dockerfile.all-in-one`でビルドしたイメージが、Artifact Registry(このTerraformが`create_artifact_registry=true`で作成する場合はapply後)にpush済みであること:
   ```bash
   docker build -f docker/Dockerfile.all-in-one -t REGION-docker.pkg.dev/PROJECT_ID/agent-search/agent-search:latest .
   docker push REGION-docker.pkg.dev/PROJECT_ID/agent-search/agent-search:latest
   ```
4. `gcloud auth application-default login`、またはCI環境では適切なサービスアカウント認証が設定済みであること。

## 使い方

```bash
cd terraform/gcp
cp backend.hcl.example backend.hcl        # 編集してバケット名を設定
cp terraform.tfvars.example terraform.tfvars  # 編集してproject_id等を設定

terraform init -backend-config=backend.hcl
terraform plan
terraform apply
```

## 注意点

- **公開範囲**: サービスは`allow_unauthenticated`相当(`members = ["allUsers"]`)で全世界に公開される。現状のADK A2Aクライアントはサービス間呼び出しにGCP IDトークンを付与しないため、IAM Invoker制限に切り替える場合はアプリケーション側の認証対応が別途必要になる。
- **LLM認証**: デフォルト(`use_vertex_ai = true`)ではVertex AI + Cloud RunランタイムサービスアカウントのADCを使う(`roles/aiplatform.user`を自動付与)。Gemini API Keyを使う場合は`use_vertex_ai = false`と`google_api_key_secret_id`を設定する。
- **メモリ**: 1コンテナで3プロセスを起動するため、デフォルトの`memory = "1Gi"`は単一プロセス構成より余裕を持たせている。負荷に応じて調整する。
- **ポート**: Cloud Runが外部公開するのはSlack Bot用ポート(デフォルト8080、`$PORT`を動的に読む)のみ。Agent Team(8000)・Slack Agent(8001)はコンテナ内`localhost`でのみ疎通し、外部からは到達しない。
- **セッション永続化(GCS)**: `session_storage_bucket_name`を設定すると、セッション(会話履歴)永続化用のGCSバケットを作成し、Cloud RunランタイムSAへの権限付与、`config__session__backend=gcs`等の環境変数配線まですべて自動で行う(`shared/gcs_session_service.py`のバックエンド)。**バケット名はGCP全体でグローバルに一意**である必要がある点に注意(Artifact Registryリポジトリ名やCloud Runサービス名と異なりプロジェクトスコープではない)。未設定であればデフォルトの`in_memory`のまま(スケールアウト時に会話継続がインスタンス間で共有されない点は許容する運用向け)。

## 変数一覧

`variables.tf`を参照。`project_id` / `region` / `image` / `github_token_secret_id` / `slack_user_token_secret_id` / `slack_bot_token_secret_id`が必須、それ以外はデフォルト値を持つ。
