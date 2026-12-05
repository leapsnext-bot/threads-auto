"""Threadsの許可画面のあとに出たURL（?code=... 付き）から、長期の鍵を作る

使い方（GitHub Actions「Threadsの鍵をURLから登録」で実行）:
  AUTH_URL     … 許可したあとにブラウザのアドレス欄に出たURL（まるごと）
  EXPECT_USER  … 鍵を作りたいアカウント名（違うアカウントの鍵ができたら止める）
  THREADS_APP_SECRET … GitHubのシークレット
成功したら新しい鍵を標準出力に出す（ログには出さない）。
"""
import os
import sys
from urllib.parse import parse_qs, urlparse

import requests

APP_ID = "1511509957457772"
REDIRECT_URI = "https://github.com/leapsnext-bot/threads-auto/"
API = "https://graph.threads.net"


def fail(msg):
    print(f"❌ {msg}", file=sys.stderr)
    sys.exit(1)


def main():
    url = os.environ.get("AUTH_URL", "").strip()
    expect = os.environ.get("EXPECT_USER", "").strip().lstrip("@")
    secret = os.environ.get("THREADS_APP_SECRET", "")
    code = (parse_qs(urlparse(url).query).get("code") or [""])[0].split("#")[0]
    if not code:
        fail("貼り付けたURLに code が見つかりません。許可したあとのアドレス欄のURLをまるごと貼ってください。")
    if not secret:
        fail("THREADS_APP_SECRET が登録されていません。")
    r = requests.post(f"{API}/oauth/access_token", data={
        "client_id": APP_ID, "client_secret": secret, "grant_type": "authorization_code",
        "redirect_uri": REDIRECT_URI, "code": code}, timeout=60)
    if r.status_code != 200 or "access_token" not in r.json():
        fail(f"鍵の受け取りに失敗しました（URLは1時間・1回だけ使えます。もう一度リンクから許可してください）: {r.text[:300]}")
    short = r.json()["access_token"]
    r = requests.get(f"{API}/access_token", params={
        "grant_type": "th_exchange_token", "client_secret": secret, "access_token": short}, timeout=60)
    if r.status_code != 200 or "access_token" not in r.json():
        fail(f"長期の鍵への交換に失敗しました: {r.text[:300]}")
    token = r.json()["access_token"]
    me = requests.get(f"{API}/v1.0/me", params={"fields": "username", "access_token": token}, timeout=60).json()
    user = me.get("username", "")
    if expect and user != expect:
        fail(f"できた鍵は @{user} のものでした（欲しいのは @{expect}）。{expect} でログインし直してください。")
    print(f"✅ @{user} の鍵を作りました", file=sys.stderr)
    print(token)


if __name__ == "__main__":
    main()
