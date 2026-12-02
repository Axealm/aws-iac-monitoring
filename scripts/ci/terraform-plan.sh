#!/usr/bin/env bash
# CI（GitHub Actions）で dev 環境の terraform plan を実行し、公開してよい要約だけを出す。
#
# - plan の全文は表示しない。全文には ARN（アカウント ID）や ID が入るため。
#   表示するのは、リソースの種類と操作ごとの件数だけ（scripts/ci/plan_summary.py）。
# - 失敗したときは、原因が分かるようにエラーの部分を表示する。そのときも 12桁の数字は伏せる。
# - state のロックは取らない（-lock=false）。CI のロールは読み取りだけで、ロックのファイルを書けない。
# - 接続を許可する IP とメールアドレスには、仮の値を渡す。自分の値を CI に置かないため。
#   そのため、環境が動いているときは、この2つに関係するリソースが「変更」として数えられる。
#
# 必要な環境変数:
#   TF_STATE_BUCKET   state 用の S3 バケットの名前（GitHub の Secrets から渡す）
#   AWS の認証情報     aws-actions/configure-aws-credentials が設定する
set -uo pipefail

: "${TF_STATE_BUCKET:?TF_STATE_BUCKET がありません}"

cd "$(dirname "$0")/../.." || exit 1
root="$PWD"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

export TF_IN_AUTOMATION=1
export TF_INPUT=0
# 文書用に予約されたアドレス（RFC 5737）と、例示用のドメイン（RFC 2606）
export TF_VAR_allowed_http_cidrs='["203.0.113.10/32"]'
export TF_VAR_alarm_email='ci@example.com'

mask() { sed -E 's/[0-9]{12}/<ACCOUNT_ID>/g'; }

fail() {
  echo "$1 に失敗しました。エラーの部分だけを表示します（12桁の数字は伏せています）。"
  grep -E -A12 '^(│ )?Error' "$2" | mask | head -80
  exit 1
}

cd terraform/envs/dev || exit 1

terraform init -no-color -backend-config="bucket=${TF_STATE_BUCKET}" > "$work/init.log" 2>&1 \
  || fail "terraform init" "$work/init.log"

terraform plan -no-color -lock=false -out="$work/tfplan" > "$work/plan.log" 2>&1 \
  || fail "terraform plan" "$work/plan.log"

terraform show -json "$work/tfplan" > "$work/plan.json" 2> "$work/show.log" \
  || fail "terraform show" "$work/show.log"

python3 "$root/scripts/ci/plan_summary.py" < "$work/plan.json" > "$work/summary.md" || exit 1

cat "$work/summary.md"
if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  cat "$work/summary.md" >> "$GITHUB_STEP_SUMMARY"
fi
