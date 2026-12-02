# GitHub Actions から terraform plan を実行するための、認証の入口と IAM ロール。
#
# - アクセスキーは作らない。GitHub が発行する短期のトークン（OIDC）を、AWS の一時的な認証情報に交換する。
# - ロールを使えるのは、このリポジトリの pull_request で動くワークフローだけ。
#   フォークからの PR には、GitHub がトークンを渡さない。
# - 権限は読み取りだけ。plan はロックを取らずに実行するので（-lock=false）、state への書き込みも許可しない。
#   apply は CI では行わない。
# - 消さずに残すものなので、state 用のバケットと同じ bootstrap に置く。費用はかからない。

data "aws_partition" "current" {}

locals {
  github_oidc_host = "token.actions.githubusercontent.com"
  account_id       = data.aws_caller_identity.current.account_id
  partition        = data.aws_partition.current.partition
}

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://${local.github_oidc_host}"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_policy_document" "ci_plan_assume_role" {
  statement {
    sid     = "GitHubActionsPullRequestOnly"
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "${local.github_oidc_host}:aud"
      values   = ["sts.amazonaws.com"]
    }

    # ワイルドカードを使わず、「このリポジトリの pull_request」だけに一致させる。
    condition {
      test     = "StringEquals"
      variable = "${local.github_oidc_host}:sub"
      values   = ["repo:${var.github_repository}:pull_request"]
    }
  }
}

resource "aws_iam_role" "ci_plan" {
  name                 = "${var.project}-ci-plan"
  description          = "Read-only role for terraform plan in GitHub Actions (pull requests of ${var.github_repository})."
  assume_role_policy   = data.aws_iam_policy_document.ci_plan_assume_role.json
  max_session_duration = 3600
}

# plan に必要な読み取りだけを許可する。
# AWS 管理の ReadOnlyAccess は使わない。S3 のオブジェクトや SSM Parameter Store の値
# （Zabbix のパスワード）まで読めてしまうため。
data "aws_iam_policy_document" "ci_plan" {
  #checkov:skip=CKV_AWS_356:ec2:Describe* と cloudwatch:DescribeAlarms は、リソースを指定できない読み取りの操作。ほかの文はプロジェクトの名前で絞っている
  statement {
    sid       = "ReadDevState"
    effect    = "Allow"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.tfstate.arn}/envs/dev/*"]
  }

  statement {
    sid    = "ReadProjectBucketSettings"
    effect = "Allow"
    actions = [
      "s3:ListBucket",
      "s3:GetBucket*",
      "s3:Get*Configuration",
    ]
    resources = ["arn:${local.partition}:s3:::${var.project}-*"]
  }

  # Describe 系はリソースを指定できない。
  statement {
    sid    = "DescribeNetworkAndInstances"
    effect = "Allow"
    actions = [
      "ec2:Describe*",
      "cloudwatch:DescribeAlarms",
    ]
    resources = ["*"]
  }

  statement {
    sid    = "ReadProjectIam"
    effect = "Allow"
    actions = [
      "iam:GetRole",
      "iam:GetRolePolicy",
      "iam:ListRolePolicies",
      "iam:ListAttachedRolePolicies",
      "iam:GetInstanceProfile",
      "iam:ListInstanceProfilesForRole",
    ]
    resources = [
      "arn:${local.partition}:iam::${local.account_id}:role/${var.project}-*",
      "arn:${local.partition}:iam::${local.account_id}:instance-profile/${var.project}-*",
    ]
  }

  statement {
    sid    = "ReadProjectAlerts"
    effect = "Allow"
    actions = [
      "sns:GetTopicAttributes",
      "sns:GetSubscriptionAttributes",
      "sns:ListTagsForResource",
      "cloudwatch:ListTagsForResource",
    ]
    resources = [
      "arn:${local.partition}:sns:${var.region}:${local.account_id}:${var.project}-*",
      "arn:${local.partition}:cloudwatch:${var.region}:${local.account_id}:alarm:${var.project}-*",
    ]
  }

  # Amazon Linux 2023 の AMI の ID。AWS が公開しているパラメータだけを読める。
  statement {
    sid       = "ReadPublicAmiParameter"
    effect    = "Allow"
    actions   = ["ssm:GetParameter"]
    resources = ["arn:${local.partition}:ssm:${var.region}::parameter/aws/service/ami-amazon-linux-latest/*"]
  }
}

resource "aws_iam_role_policy" "ci_plan" {
  name   = "${var.project}-ci-plan-read"
  role   = aws_iam_role.ci_plan.name
  policy = data.aws_iam_policy_document.ci_plan.json
}
