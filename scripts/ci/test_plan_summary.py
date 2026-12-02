"""plan_summary.py のテスト。

いちばん確かめたいのは「値が要約に出ないこと」。

    python3 -m unittest discover -s scripts/ci -v
"""
import unittest

import plan_summary

ACCOUNT_ID = "123456789012"
SECRET_IP = "198.51.100.23/32"
SECRET_MAIL = "someone@example.com"


def change(rtype, actions, name="this", mode="managed", after=None):
    return {
        "address": f"module.x.{rtype}.{name}",
        "mode": mode,
        "type": rtype,
        "name": name,
        "change": {"actions": actions, "after": after or {}},
    }


PLAN = {
    "resource_changes": [
        change("aws_instance", ["create"], name="monitor"),
        change("aws_instance", ["create"], name="web"),
        change("aws_sns_topic", ["update"], after={"arn": f"arn:aws:sns:ap-northeast-1:{ACCOUNT_ID}:alerts"}),
        change("aws_vpc_security_group_ingress_rule", ["delete", "create"], after={"cidr_ipv4": SECRET_IP}),
        change("aws_sns_topic_subscription", ["delete"], name=SECRET_MAIL, after={"endpoint": SECRET_MAIL}),
        change("aws_vpc", ["no-op"]),
        change("aws_ssm_parameter", ["read"], mode="data"),
    ]
}


class SummarizeTest(unittest.TestCase):
    def test_counts_by_type_and_action(self):
        result = plan_summary.summarize(PLAN)
        self.assertEqual(result["aws_instance"]["create"], 2)
        self.assertEqual(result["aws_sns_topic"]["update"], 1)
        self.assertEqual(result["aws_vpc_security_group_ingress_rule"]["replace"], 1)
        self.assertEqual(result["aws_sns_topic_subscription"]["delete"], 1)

    def test_ignores_noop_and_data_sources(self):
        result = plan_summary.summarize(PLAN)
        self.assertNotIn("aws_vpc", result)
        self.assertNotIn("aws_ssm_parameter", result)

    def test_empty_plan(self):
        self.assertEqual(plan_summary.summarize({}), {})
        self.assertIn("変更はありません", plan_summary.render({}))

    def test_unexpected_type_name_is_not_printed(self):
        odd = {"resource_changes": [change(f"aws_{ACCOUNT_ID}; rm -rf", ["create"])]}
        text = plan_summary.render(plan_summary.summarize(odd))
        self.assertNotIn(ACCOUNT_ID, text)
        self.assertIn("(unknown)", text)


class RenderTest(unittest.TestCase):
    def setUp(self):
        self.text = plan_summary.render(plan_summary.summarize(PLAN))

    def test_totals(self):
        self.assertIn("作成 2 / 変更 1 / 削除 1 / 作り直し 1", self.text)

    def test_values_and_names_do_not_leak(self):
        for secret in (ACCOUNT_ID, SECRET_IP, "198.51.100", SECRET_MAIL, "monitor", "module.x"):
            self.assertNotIn(secret, self.text)


if __name__ == "__main__":
    unittest.main()
