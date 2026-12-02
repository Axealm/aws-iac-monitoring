variable "region" {
  description = "リソースを作るリージョン"
  type        = string
  default     = "ap-northeast-1"
}

variable "project" {
  description = "プロジェクト名。リソース名とタグに使う"
  type        = string
  default     = "aws-iac-monitoring"
}

variable "budget_limit_usd" {
  description = "月額の予算（米ドル）。既定の 7 ドルは約 1,000 円"
  type        = string
  default     = "7"

  validation {
    condition     = can(tonumber(var.budget_limit_usd)) && tonumber(var.budget_limit_usd) > 0
    error_message = "budget_limit_usd には 0 より大きい数値を指定してください。"
  }
}

variable "budget_email" {
  description = "予算の通知を受け取るメールアドレス。terraform.tfvars に書き、リポジトリには入れない"
  type        = string
  sensitive   = true

  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.budget_email))
    error_message = "budget_email にはメールアドレスを指定してください。"
  }
}

# GitHub が OIDC のトークンに入れる sub の先頭部分。リポジトリごとに決まっている。
# 新しいリポジトリでは、名前に加えて、変わらない ID が入る（repo:OWNER@ID/NAME@ID）。
# リポジトリを消して同じ名前で作り直しても、別の ID になるので一致しない。
# 値は次のコマンドで確かめる（推測で書かない）:
#   gh api repos/OWNER/NAME/actions/oidc/customization/sub --jq .sub_claim_prefix
variable "github_oidc_subject_prefix" {
  description = "CI から terraform plan を実行できる GitHub リポジトリの、OIDC の sub の先頭部分"
  type        = string
  default     = "repo:Axealm@167041941/aws-iac-monitoring@1473938085"

  validation {
    condition     = can(regex("^repo:[A-Za-z0-9_.@-]+/[A-Za-z0-9_.@-]+$", var.github_oidc_subject_prefix))
    error_message = "github_oidc_subject_prefix は repo:OWNER/NAME か repo:OWNER@ID/NAME@ID の形で指定してください。"
  }
}
