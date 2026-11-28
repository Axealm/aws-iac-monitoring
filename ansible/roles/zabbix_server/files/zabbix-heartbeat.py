#!/usr/bin/python3
"""Zabbix サーバーが動いていることを確かめ、動いていれば CloudWatch に値を1つ送る。

systemd タイマー（zabbix-heartbeat.timer）から、1分ごとに呼ばれる。

次の3つをすべて満たしたときだけ、値を送る。1つでも満たさなければ送らない。
  1. zabbix-server のサービスが active
  2. Zabbix サーバーが、内部の統計の問い合わせ（zabbix.stats）に応答する
  3. Zabbix の API（apiinfo.version）が応答する

CloudWatch の側は「値が届かなくなったら異常」と判定する（デッドマンスイッチ）。
このスクリプトが動かない、認証が通らない、ネットワークが切れた、サーバーごと止まった、
という場合も、値が届かなくなるので同じアラームで分かる。

設定は環境変数で受け取る（systemd のユニットに書いてある）。
認証は、このサーバーの IAM ロールを使う（アクセスキーは置かない）。
"""

import json
import os
import socket
import struct
import subprocess
import sys
import urllib.request

UNIT = os.environ.get("HEARTBEAT_UNIT", "zabbix-server")
TRAPPER = (os.environ.get("HEARTBEAT_TRAPPER_HOST", "127.0.0.1"),
           int(os.environ.get("HEARTBEAT_TRAPPER_PORT", "10051")))
API_URL = os.environ.get("HEARTBEAT_API_URL", "http://127.0.0.1:8080/api_jsonrpc.php")
REGION = os.environ.get("HEARTBEAT_REGION", "")
NAMESPACE = os.environ.get("HEARTBEAT_NAMESPACE", "")
METRIC = os.environ.get("HEARTBEAT_METRIC", "")
TIMEOUT = 10


def service_is_active():
    result = subprocess.run(["systemctl", "is-active", "--quiet", UNIT], check=False)
    if result.returncode != 0:
        raise RuntimeError("%s is not active" % UNIT)


def read_exactly(sock, size):
    data = b""
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise RuntimeError("connection closed by the Zabbix server")
        data += chunk
    return data


def server_answers_stats():
    """Zabbix のプロトコルで、サーバーに内部の統計を問い合わせる。

    サーバーの設定で StatsAllowedIP=127.0.0.1 を許可している。
    """
    body = json.dumps({"request": "zabbix.stats"}).encode()
    packet = b"ZBXD\x01" + struct.pack("<II", len(body), 0) + body
    with socket.create_connection(TRAPPER, timeout=TIMEOUT) as sock:
        sock.settimeout(TIMEOUT)
        sock.sendall(packet)
        header = read_exactly(sock, 13)
        if header[:4] != b"ZBXD":
            raise RuntimeError("unexpected reply from the Zabbix server")
        (length, _reserved) = struct.unpack("<II", header[5:13])
        if length > 1024 * 1024:
            raise RuntimeError("reply from the Zabbix server is too large")
        reply = json.loads(read_exactly(sock, length))
    if reply.get("response") != "success":
        raise RuntimeError("zabbix.stats failed: %s" % reply.get("info", reply.get("response")))


def api_answers():
    request = urllib.request.Request(
        API_URL,
        data=json.dumps({"jsonrpc": "2.0", "method": "apiinfo.version", "params": [], "id": 1}).encode(),
        headers={"Content-Type": "application/json-rpc"},
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310 (URL は自分のサーバー)
        reply = json.load(response)
    if "result" not in reply:
        raise RuntimeError("apiinfo.version failed: %s" % reply.get("error"))


def send_heartbeat():
    subprocess.run(
        ["/usr/bin/aws", "cloudwatch", "put-metric-data", "--region", REGION,
         "--namespace", NAMESPACE, "--metric-name", METRIC, "--value", "1", "--unit", "Count"],
        check=True, timeout=30,
    )


def main():
    if not (REGION and NAMESPACE and METRIC):
        print("HEARTBEAT_REGION / HEARTBEAT_NAMESPACE / HEARTBEAT_METRIC are required", file=sys.stderr)
        return 2
    checks = (("service", service_is_active), ("stats", server_answers_stats), ("api", api_answers))
    for name, check in checks:
        try:
            check()
        except Exception as error:  # どんな失敗でも「送らない」にする
            print("heartbeat not sent: check '%s' failed: %s" % (name, error), file=sys.stderr)
            return 1
    try:
        send_heartbeat()
    except Exception as error:
        print("heartbeat not sent: put-metric-data failed: %s" % error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
