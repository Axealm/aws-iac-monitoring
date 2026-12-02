#!/usr/bin/env python3
"""terraform plan の結果（JSON）から、公開してよい要約だけを作る。

    terraform show -json tfplan | python3 scripts/ci/plan_summary.py

出すのは「リソースの種類」と「操作（作成・変更・削除・作り直し）ごとの件数」だけ。
属性の値（ARN、ID、IP アドレス、メールアドレスなど）と、リソースの名前は出さない。
公開リポジトリの CI のログと PR の要約に載せても、アカウントの情報が漏れないようにするため。

標準ライブラリだけを使う。
"""
import json
import re
import sys
from collections import Counter

# 操作の並び（terraform の actions）→ 表示する列
ACTION_COLUMNS = {
    ("create",): "create",
    ("update",): "update",
    ("delete",): "delete",
    ("delete", "create"): "replace",
    ("create", "delete"): "replace",
}
COLUMNS = ["create", "update", "delete", "replace"]
LABELS = {"create": "作成", "update": "変更", "delete": "削除", "replace": "作り直し"}

# 種類の名前として出してよい形（aws_instance など）。それ以外は出さない。
SAFE_TYPE = re.compile(r"^[a-z][a-z0-9_]*$")


def summarize(plan):
    """plan の JSON（dict）を、{種類: Counter(列: 件数)} にまとめる。"""
    by_type = {}
    for change in plan.get("resource_changes") or []:
        if change.get("mode") != "managed":
            continue
        actions = tuple((change.get("change") or {}).get("actions") or [])
        column = ACTION_COLUMNS.get(actions)
        if column is None:  # no-op、read など
            continue
        rtype = str(change.get("type", ""))
        if not SAFE_TYPE.match(rtype):
            rtype = "(unknown)"
        by_type.setdefault(rtype, Counter())[column] += 1
    return by_type


def render(by_type):
    """要約を Markdown にする。"""
    total = Counter()
    for counts in by_type.values():
        total.update(counts)

    lines = ["## terraform plan（dev）の要約", ""]
    lines.append(
        "**"
        + " / ".join(f"{LABELS[c]} {total[c]}" for c in COLUMNS)
        + "**"
    )
    lines.append("")
    if not by_type:
        lines.append("変更はありません。")
    else:
        lines.append("| リソースの種類 | " + " | ".join(LABELS[c] for c in COLUMNS) + " |")
        lines.append("|---|" + "---:|" * len(COLUMNS))
        for rtype in sorted(by_type):
            counts = by_type[rtype]
            cells = " | ".join(str(counts[c]) if counts[c] else "" for c in COLUMNS)
            lines.append(f"| `{rtype}` | {cells} |")
    lines.append("")
    lines.append(
        "属性の値とリソースの名前は表示していません（公開リポジトリのため）。"
        "CI では、接続を許可する IP とメールアドレスに仮の値を渡しています。"
    )
    return "\n".join(lines) + "\n"


def main():
    try:
        plan = json.load(sys.stdin)
    except json.JSONDecodeError:
        # 中身を表示すると値が漏れるおそれがあるので、理由だけを出す
        print("plan の JSON を読めませんでした。", file=sys.stderr)
        return 1
    sys.stdout.write(render(summarize(plan)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
