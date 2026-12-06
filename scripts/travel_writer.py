"""旅行の裏技：毎週、最新のマイル・新幹線・ホテルのお得情報を調べて投稿を作り足す

1. Claude（ウェブ検索つき）が、今やっているキャンペーンを調べる
2. 旅行アカウント（Threads）用の「今週のお得情報」7本（夜の枠）と、いつでも使える興味づけ投稿14本を作る
   X用にも「今週のお得情報」7本（昼の枠）を作る
3. 文字数・禁止ワード・期限・重複をチェックして、合格したものだけ投稿リストに入れる
4. 調べた出典を state/travel_sources.md に残す
環境変数: ANTHROPIC_API_KEY, TRAVEL_MODEL（省略時 claude-sonnet-5-5）, DRY_RUN=1
"""
import json
import os
import re
import sys
from datetime import date, timedelta

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, now_jst, summary  # noqa: E402

TRAVEL_FILE = os.path.join(ROOT, "posts_travel.txt")
X_FILE = os.path.join(ROOT, "x_posts.txt")
SOURCES = os.path.join(ROOT, "state", "travel_sources.md")
NG = ["必ず", "絶対", "確実", "誰でも", "保証", "稼げ", "儲か", "月収", "年収", "ムアライフ", "MWR",
      "ネットワーク", "副業", "投資", "不労所得"]

SYSTEM = """あなたは Threads アカウント「旅行の裏技｜お得旅」（運営：あらいたかひで）の投稿担当です。
目的は、旅行好きの人に「知ってる人だけ得してる」と感じてもらい、無料の公式LINEに登録してもらうことです。

【やること】
1. ウェブ検索で、日本で「今」実施中の旅行のお得情報を調べる。対象：ANA・JALのマイルのキャンペーン、
   ポイント（Vポイント・楽天・dポイントなど）とマイルの交換キャンペーン、新幹線の割引きっぷ・早特、
   ホテルや旅行予約サイトのセール、航空会社のセール。公式サイトや信頼できるニュースを優先する。
2. 調べた事実だけを使って、投稿を作る。

【絶対のルール】
・出典に書いてあることだけを書く。数字・期限・条件は出典どおり。分からないことは書かない
・期限が今日から7日以内に終わるものや、期限が分からない短期セールは使わない
・「必ず」「絶対」「誰でも」「半額」などの言い切りや、お金が増える・稼げる話は書かない
・ネットワークビジネス、ムアライフ、副業、投資の話は書かない
・やり方をすべて説明しない（くわしくは無料LINEで、という興味づけ）
・口調はやわらかく、関西弁が少しまざる本音のトーン。絵文字は0〜2個

【出力】次のJSONだけを出力する（前後に説明を書かない。本文の中では半角の " を使わず、かぎかっこ「」を使う。改行は \\n と書く）
{"deals": [ 7件 {"threads": "Threads用本文（150〜350文字。最後は「くわしくは無料LINEで。コメントに「裏技」と書いてね」で終える）",
                 "x": "X用本文（全角120文字以内。最後は「続きは固定ポストの無料LINEで。」）",
                 "title": "キャンペーン名", "source": "出典URL", "deadline": "YYYY-MM-DD または 常設"} ],
 "evergreen": [ 14件 "Threads用の興味づけ投稿（150〜300文字。特定のキャンペーンに頼らない、マイル・ポイント・新幹線・ホテル・家族旅行の気づき。最後は「コメントに「裏技」と書いてね」か「続きは無料LINEで（プロフィールから）」）" ]}
"""


def ask(today):
    messages = [{"role": "user", "content": f"今日は{today}です。今週分の投稿を作ってください。最後に、指定のJSONだけを出力してください。"}]
    text, stop = "", ""
    for _ in range(6):  # 検索が長いと途中で一度止まる（pause_turn）ので、続きを頼む
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01",
                     "content-type": "application/json"},
            json={"model": os.environ.get("TRAVEL_MODEL", "claude-sonnet-5-5"), "max_tokens": 16000,
                  "system": SYSTEM,
                  "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": 10}],
                  "messages": messages},
            timeout=900)
        if r.status_code != 200:
            raise RuntimeError(f"Claudeへの問い合わせに失敗: {r.status_code} {r.text[:500]}")
        res = r.json()
        stop = res.get("stop_reason")
        text = "".join(b.get("text", "") for b in res["content"] if b.get("type") == "text")
        if stop == "pause_turn":
            messages.append({"role": "assistant", "content": res["content"]})
            continue
        break
    m = re.search(r"\{\s*\"deals\".*\}", text, re.S)
    if not m:
        raise RuntimeError(f"答えにJSONが見つかりませんでした（止まった理由: {stop}）: {text[-400:]}")
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        pass
    # 形が崩れていたら、検索なしで「正しいJSONに直して」と頼む
    r = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json={"model": os.environ.get("TRAVEL_MODEL", "claude-sonnet-5-5"), "max_tokens": 16000,
              "messages": [{"role": "user", "content": "次の文章は壊れたJSONです。中身（文章）は1文字も変えずに、"
                            "JSONとして正しい形に直したものだけを出力してください。\n\n" + m.group(0)}]},
        timeout=600)
    fixed = "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")
    m2 = re.search(r"\{\s*\"deals\".*\}", fixed, re.S)
    if not m2:
        raise RuntimeError("JSONの修正に失敗しました")
    return json.loads(m2.group(0))


def x_len(t):
    return sum(1 if ord(c) < 0x1100 else 2 for c in t)


def ok_text(t, limit, xmode=False):
    if not t or any(w in t for w in NG) or "半額" in t:
        return False
    return (x_len(t) <= limit) if xmode else (len(t) <= limit)


def read_blocks(path):
    text = open(path, encoding="utf-8").read()
    head, body = text.split("\n【1】\n", 1)
    parts = [p.strip() for p in re.split(r"^【\d+】\n", "【1】\n" + body, flags=re.M)[1:]]
    return head.rstrip(), parts


def write_blocks(path, head, parts):
    with open(path, "w", encoding="utf-8") as f:
        f.write(head + "\n\n" + "\n\n".join(f"【{n}】\n{p}" for n, p in enumerate(parts, 1)) + "\n")


def first_unposted(parts, state_file, platform):
    os.environ["PLATFORM"] = platform
    import importlib
    import post
    importlib.reload(post)
    done = {r.split("\t")[0] for r in open(os.path.join(ROOT, state_file), encoding="utf-8")} \
        if os.path.exists(os.path.join(ROOT, state_file)) else set()
    for i, p in enumerate(parts):
        text, _ = post.split_slot(p)
        if post.record_id(text, None) not in done:
            return i
    return len(parts)


def main():
    dry = os.environ.get("DRY_RUN") == "1"
    today = now_jst().date()
    data = ask(today.isoformat())
    limit_day = today + timedelta(days=7)

    deals, srcs = [], []
    for d in data.get("deals", []):
        dl = str(d.get("deadline", "")).strip()
        if dl != "常設":
            try:
                if date.fromisoformat(dl) < limit_day:
                    continue
            except ValueError:
                continue
        if not str(d.get("source", "")).startswith("http"):
            continue
        if ok_text(d.get("threads", ""), 480) and ok_text(d.get("x", ""), 270, xmode=True):
            deals.append(d)
            srcs.append(f"- {d.get('title', '')}（期限：{dl}）{d['source']}")
    evergreen = [t for t in data.get("evergreen", []) if ok_text(t, 480)]

    head, tparts = read_blocks(TRAVEL_FILE)
    existing = {p.split("\n")[0] for p in tparts}
    evergreen = [t for t in evergreen if t.split("\n")[0] not in existing]
    i = first_unposted(tparts, "state/travel_posted.tsv", "threads")
    tparts = tparts[:i] + ["［夜］\n" + d["threads"] for d in deals] + tparts[i:] + evergreen

    xhead, xparts = read_blocks(X_FILE)
    j = first_unposted(xparts, "state/x_posted.tsv", "x")
    xparts = xparts[:j] + ["［昼］\n" + d["x"] for d in deals] + xparts[j:]

    msg = f"✈️ 旅行のお得情報を作り足しました：今週のお得情報 {len(deals)}本（Threads夜・X昼）、興味づけ {len(evergreen)}本"
    if dry:
        print(msg)
        print("\n\n".join(d["threads"] for d in deals[:2]))
        return
    write_blocks(TRAVEL_FILE, head, tparts)
    write_blocks(X_FILE, xhead, xparts)
    with open(SOURCES, "a", encoding="utf-8") as f:
        f.write(f"\n## {today.isoformat()} に調べたお得情報\n" + ("\n".join(srcs) or "- 合格したものなし") + "\n")
    summary(msg)


if __name__ == "__main__":
    main()
