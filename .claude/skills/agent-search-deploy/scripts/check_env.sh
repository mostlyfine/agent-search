#!/usr/bin/env bash
# agent-search の起動に必須の環境変数が設定されているかを確認する。
# 値そのものは出力せず、設定有無のみを表示する。
set -u

required_vars=(
  GOOGLE_API_KEY
  GITHUB_TOKEN
  SLACK_USER_TOKEN
  SLACK_BOT_TOKEN
  SLACK_APP_TOKEN
)

missing=()

echo "必須環境変数の設定状況:"
for var in "${required_vars[@]}"; do
  if [ -n "${!var:-}" ]; then
    echo "  [OK]      $var"
  else
    echo "  [MISSING] $var"
    missing+=("$var")
  fi
done

if [ "${#missing[@]}" -gt 0 ]; then
  echo
  echo "未設定の環境変数があります: ${missing[*]}"
  exit 1
fi

echo
echo "全ての必須環境変数が設定されています。"
exit 0
