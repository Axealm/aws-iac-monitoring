# 障害注入テスト

監視が「実際に壊れたときに気づけるか」を確かめるために、わざと障害を起こしたテストの記録。
実施日は 2026-11-27（1〜4）と 2026-11-29（5）。対象は dev 環境の web サーバー（t3.micro、Amazon Linux 2023）。5 だけは監視サーバー（t3.small）が対象。

- 手順はすべてスクリプトにしてある（`scripts/fault-injection/`）。
- 時刻の記録は `docs/evidence/*.json` にある。この文書の数値は、その記録と CloudWatch のアラーム履歴から取った。
- 個人の学習・検証用の環境での結果であり、本番運用の実績ではない。

## 結果のまとめ

5種類とも、期待したアラートが発報し、復旧させると解消した。出てはいけないアラートは出なかった。

| # | 注入した障害 | 検知したアラート | 注入から検知まで | 復旧から解消まで | 結果 |
|---|---|---|---|---|---|
| 1 | nginx を止める | Zabbix: nginx is not running | 11 秒 | 約 20 秒 | PASS |
| | | Zabbix: HTTP check of /omikuji failed | 17 秒 | 約 25 秒 | |
| 2 | chronyd を止める | Zabbix: chronyd is not running | 数秒（下の注記） | 約 25 秒 | PASS |
| 3 | CPU に負荷をかける | Zabbix: CPU utilization is above 80% for 2 minutes | 128 秒 | 約 55 秒 | PASS |
| | | CloudWatch: web-cpu-high が ALARM | 約 118 秒 | 約 99 秒 | |
| 4 | おみくじ API を止める | Zabbix: omikuji API is not running | 9 秒 | 約 25 秒 | PASS |
| | | Zabbix: /omikuji returns 502 (nginx is up, the API behind it is down) | 14 秒 | 約 30 秒 | |
| | | Zabbix: HTTP check of /omikuji failed | 14 秒 | 約 30 秒 | |
| 5 | Zabbix サーバーを止める | CloudWatch: zabbix-heartbeat-missing が ALARM（Zabbix のアラートは 0 件） | 約 169 秒（直す前は約 457 秒） | 約 116 秒 | PASS |

5 は、あとから足したテスト（下の「監視する側を止めるテスト」）。

### 数値の読み方（注記）

- **時間は目安。** 注入の時刻は「SSM 経由のコマンドが終わったことを確認できた時点」で記録している。実際にサービスが止まったのは、その数秒前。そのため「注入から検知まで」は、実際より数秒短く出ている。
- **chronyd の「数秒」** は、記録上は 0 秒になっている。上の理由に加えて、たまたま値を取るタイミングの直前に止まったため。値を取る間隔は 30 秒なので、検知までの時間は最大で 30 秒程度になる。
- **解消までの時間** は、5 秒おきに確認した結果なので、5 秒の幅がある。
- **各テストは1回ずつ** の結果（この表）。nginx・chronyd・おみくじ API は、作り直した環境でもう1回実施した（下の「通しの確認」）。ばらつきは測っていない。

## 分かったこと

### 1. 障害の場所を切り分けられる

nginx とおみくじ API を別々のサービスにして、それぞれの稼働と HTTP の応答を監視した。その結果、同じ「/omikuji が見られない」という症状でも、アラートの組み合わせで原因を切り分けられた。

| 起きたこと | nginx のアラート | API のアラート | HTTP 502 のアラート | HTTP 監視のアラート |
|---|---|---|---|---|
| nginx が止まった（テスト1） | 発報 | なし | なし | 発報 |
| API だけが止まった（テスト4） | なし | 発報 | 発報 | 発報 |

テスト4では、nginx は動いたままなので nginx のアラートは出ず、「nginx は動いているが、裏の API が止まっている」という件名のアラートが出た。

### 2. Zabbix と CloudWatch の役割分担は、設計どおりだった

| テスト | Zabbix | CloudWatch |
|---|---|---|
| 1. nginx 停止 | 検知した | 検知しない |
| 2. chronyd 停止 | 検知した | 検知しない |
| 3. CPU 負荷 | 検知した | 検知した |
| 4. おみくじ API 停止 | 検知した | 検知しない |

サービスやプロセスの停止は OS の中の出来事なので、CloudWatch の標準のメトリクスでは分からない。Zabbix が受け持つ。CloudWatch は、EC2 を外から見られるので、Zabbix サーバー自身が止まった場合や OS が応答しない場合に役立つ（ステータスチェックのアラーム。今回のテストでは発報させていない）。

### 3. CloudWatch の検知は、予想より早かった

設計の時点では「CloudWatch は 5 分間隔の値を使うので、Zabbix より遅い」と考えていた。実際には、CPU 負荷を CloudWatch は約 118 秒、Zabbix は 128 秒で検知し、ほぼ同じだった。

- CloudWatch のアラーム履歴では、12:11:38 に ALARM、12:13:38 に OK になっていた。
- EC2 の基本モニタリングは 5 分に 1 回しか値を送らない。今回は、負荷をかけ始めてから約 2 分後に、たまたまその 1 回が来た。
- 値が来るタイミングしだいで、検知は 1 分後にも 6 分後にもなりうる。**今回の 118 秒は「運が良かった場合」の値で、最悪の場合は 5〜6 分かかる。**
- Zabbix の 128 秒は、「2 分間の平均が 80% を超えたら」という条件にしているため。こちらは毎回ほぼ同じ時間になる。

1回のテストの結果だけで「CloudWatch も早い」とは言えない。

## スクリーンショット

障害の履歴（Zabbix の「監視データ → 障害 → ヒストリ」）。4種類のテストで出た 7 件のアラートが、すべて「解決済」になっている。

![Zabbix の障害の履歴](images/zabbix-problems-history.jpg)

監視対象のホスト。2台ともエージェント（ZBX）が緑で、利用可能になっている。

![Zabbix のホスト一覧](images/zabbix-hosts.jpg)

サービスの稼働状態の最新の値。

![Zabbix の最新データ](images/zabbix-latest-data.jpg)

## 通知

アラートは、Zabbix と CloudWatch のどちらも、同じ SNS トピックからメールで届く。テストの間に届いたメールの件名は次のとおり。

- `[Zabbix] PROBLEM: nginx is not running on aws-iac-monitoring-dev-web` / `[Zabbix] RESOLVED: ...`
- `[Zabbix] PROBLEM: HTTP check of /omikuji failed on aws-iac-monitoring-dev-web` / `RESOLVED`
- `[Zabbix] PROBLEM: chronyd is not running on aws-iac-monitoring-dev-web` / `RESOLVED`
- `[Zabbix] PROBLEM: omikuji API is not running on aws-iac-monitoring-dev-web` / `RESOLVED`
- `[Zabbix] PROBLEM: /omikuji returns 502 on aws-iac-monitoring-dev-web (nginx is up, the API behind it is down)` / `RESOLVED`
- `[Zabbix] PROBLEM: CPU utilization is above 80% for 2 minutes on aws-iac-monitoring-dev-web` / `RESOLVED`
- `ALARM: "aws-iac-monitoring-dev-web-cpu-high" in Asia Pacific (Tokyo)` / `OK: ...`

発報と復旧の両方が届くことを、受信箱で確認した。

## 手順（再現する方法）

前提: dev 環境を apply して、`ansible-playbook site.yml` と `scripts/dev/zabbix-config.sh` を実行済みであること。SNS のメールの購読を確認済みであること。

```bash
# 通知の経路の確認（テスト通知が1通届く）
bash scripts/dev/sns-test.sh

# 短時間で終わる3種類（nginx-stop、chronyd-stop、omikuji-stop）を続けて実行
bash scripts/fault-injection/run-all.sh

# CPU 負荷（CloudWatch の検知と解消を待つので、数分〜20分かかる）
bash scripts/fault-injection/run-all.sh cpu-load

# 1つだけ実行する場合
bash scripts/fault-injection/run.sh nginx-stop

# 監視する側（Zabbix サーバー）を止める。CloudWatch の検知と解消を待つので、5〜6分かかる
bash scripts/fault-injection/run.sh zabbix-server-stop
```

1つのテストは、次の順に進む。

1. 発生中の障害が 0 件であることを確かめる（残っていれば中止する）。
2. web サーバーに障害を注入する（SSM 経由）。zabbix-server-stop だけは、監視サーバーに注入する。
3. 期待するアラートが出るまで待ち、時刻を記録する。出てはいけないアラートが出ていないかも見る。
4. 復旧させる。
5. アラートが解消するまで待ち、時刻を記録する。
6. 記録を `docs/evidence/<テスト名>.json` に保存する。

注入と復旧に使うコマンドは次のとおり。

| テスト | 注入 | 復旧 |
|---|---|---|
| nginx-stop | `systemctl stop nginx` | `systemctl start nginx` |
| chronyd-stop | `systemctl stop chronyd` | `systemctl start chronyd` |
| omikuji-stop | `systemctl stop omikuji` | `systemctl start omikuji` |
| cpu-load | CPU の数だけ空回りのループを動かす（`systemd-run`、止め忘れても 20 分で自動終了） | `systemctl stop fault-cpu-load` |
| zabbix-server-stop | `systemctl stop zabbix-server`（監視サーバーで実行） | `systemctl start zabbix-server` |

CPU クレジットは standard にしてあるので、負荷をかけても追加料金は出ない。

## 監視する側を止めるテスト（2026-11-29 に追加）

Zabbix サーバーのプロセスだけが止まると、Zabbix からのアラートは1通も届かなくなる。EC2 は正常なので、ステータスチェックと CPU のアラームも発報しない。最初の構成では、この状態に誰も気づけなかった（README の「今後の課題」に書いていた）。

これを埋めるために、ハートビート（デッドマンスイッチ）を足した。

- 監視サーバーが1分ごとに Zabbix サーバーの状態を確かめ、正常なときだけ CloudWatch に値を1つ送る（`zabbix-heartbeat.timer`）。
- 確かめるのは3つ。`zabbix-server` のサービスが active、Zabbix サーバーが内部の統計の問い合わせ（`zabbix.stats`）に応答する、Zabbix の API が応答する。
- CloudWatch のアラーム（`...-zabbix-heartbeat-missing`）は、値が2分続けて届かなければ ALARM になる。

### 結果

Zabbix サーバーを止め（`systemctl stop zabbix-server`）、CloudWatch が ALARM になったら起動した。2回実施した。

| 回 | アラームの判定の方法 | 停止から ALARM まで | 起動から OK まで | Zabbix のアラート | メール |
|---|---|---|---|---|---|
| 1 | メトリクスを直接見る。欠けたデータは「異常」として扱う | 約 457 秒 | 約 109 秒 | 0 件 | ALARM と OK が届いた |
| 2 | 欠けた1分を 0 として数える式（`FILL(heartbeat, 0)`）を見る | 約 169 秒 | 約 116 秒 | 0 件 | ALARM と OK が届いた |

- **Zabbix のアラートが 0 件なのは、期待どおり。** 止まっている側は、自分が止まったことを通知できない。CloudWatch だけが検知した。
- **1回目は、設定（2分）よりずっと遅かった。** CloudWatch は、値が欠けているとき、設定した期間より広い範囲の値を見る。その範囲の中に実際に届いた値が残っているうちは、そちらを使って OK のままにする。届いた値が範囲から出ていくまで、ALARM にならなかった。
- **2回目は、欠けた1分を 0 として数える式に変えた。** 欠けた分も「0 が届いた」として扱われるので、2分ぶんの 0 がそろった時点で ALARM になった。約 169 秒には、止めてから最初に値が欠けるまでの時間（1分以内）、2分ぶんの判定、CloudWatch がアラームを評価する間隔（1分ごと）が含まれる。
- **誤報は出なかった。** 式に変えたあと、10分間（30秒ごとに20回）アラームの状態を見て、すべて OK だった。ただし、観察したのはこの時間だけ。長い期間での誤報の有無は確かめていない。
- 時刻の記録は `docs/evidence/zabbix-server-stop-run1.json`（1回目）と `docs/evidence/zabbix-server-stop.json`（2回目）。数値の読み方は、上の注記と同じ（アラームの状態は10秒おきに確認したので、10秒の幅がある）。

### 環境を作った直後の動き

アラームは「値が届かなければ異常」なので、`terraform apply` の直後、Ansible でハートビートを入れ終わるまでは ALARM になる。今回は apply の約2分後に ALARM になり、ハートビートが届き始めてから OK に戻った。SNS の購読を先に確認していれば、ALARM と OK のメールが1通ずつ届く。

## 実施していないこと

- EC2 を止める・再起動するテスト（ステータスチェックのアラームと、Zabbix の「エージェントに届かない」の確認）
- 監視サーバーの EC2 ごと止めるテスト（ハートビートが途絶えるので同じアラームが出る、という想定の確認。確認したのは、Zabbix サーバーのプロセスを止めた場合だけ）
- ハートビートが送信をやめる条件のうち、「サービスが active でない」以外のテスト（Zabbix サーバーが応答しない、API が応答しない、CloudWatch に送れない）
- ディスクやメモリを使い切るテスト
- 同じテストの多数回の繰り返し（検知までの時間のばらつきの測定。実施したのは2回まで）

## 通しの確認（作り直した環境での2回目）

同じ日に、環境をいったん `terraform destroy` で消し、一から作り直して、同じテストをもう一度実行した（`scripts/dev/rebuild-test.sh`）。「コードだけで同じ環境を再現できるか」を確かめるためのもの。

| 手順 | 結果 |
|---|---|
| `terraform destroy` | 41 リソースを削除 |
| `terraform apply` | 41 リソースを作成（約1分） |
| インフラの確認 | 2台とも SSM で Online、22番の受信ルール 0 件、state のロックが効く |
| `ansible-playbook site.yml` | monitor: changed=34、web: changed=23、失敗 0（約6分） |
| Zabbix の監視設定 | changed=9、失敗 0 |
| 2回目の実行 | `site.yml` も監視設定も changed=0 |
| 設定の確認 | サービスはすべて active、`/omikuji` が HTTP 200、Zabbix の画面が HTTP 200、管理者の初期パスワードは使えない |
| 障害注入（3種類） | すべて PASS |
| 最後の `terraform destroy` | 41 リソースを削除。EC2・VPC・アラーム・SNS トピックが 0 になったことを確認 |

destroy を始めてから障害注入が終わるまで、約16分だった。途中で手で直した箇所はなかった。

作り直した環境での障害注入の結果（記録は `docs/evidence/rebuild/`）。

| 注入した障害 | 検知したアラート | 1回目 | 2回目（作り直した環境） |
|---|---|---|---|
| nginx を止める | nginx is not running | 11 秒 | 10 秒 |
| | HTTP check of /omikuji failed | 17 秒 | 13 秒 |
| chronyd を止める | chronyd is not running | 数秒 | 3 秒 |
| おみくじ API を止める | omikuji API is not running | 9 秒 | 7 秒 |
| | /omikuji returns 502 | 14 秒 | 9 秒 |
| | HTTP check of /omikuji failed | 14 秒 | 9 秒 |

- 2回とも、検知は30秒（値を取る間隔）以内に収まった。出てはいけないアラートは、2回とも出なかった。
- 2回の測定なので、ばらつきを語れる数ではない。「数値は目安」という注記は変わらない。
- CPU 負荷のテストは、2回目には実施していない。
- 作り直すと SNS のトピックも新しくなるので、メールの購読の確認がもう一度必要になる。確認が済む前に実行した nginx と chronyd のテストでは、Zabbix での検知と解消は確認できたが、メールは届いていない。確認後に実行したおみくじ API のテストでは、発報と復旧のメールが届いた。
