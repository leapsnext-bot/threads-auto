"""メインのThreads（leaps.takahide）：毎週、反応の良かった投稿の型を分析して、新しい投稿を作り足す

1. state/insights.json（直近の投稿ごとの表示・いいね・コメント）と、その投稿の本文を集める
2. Claude が「伸びた型」と「伸びなかった型」を見比べて、新しい投稿14本を作る
   （朝＝AI司令室／昼＝気づき・ご縁／夜＝実話・笑縁LIVEへの誘い）
3. 禁止ワード・文字数・重複をチェックして、合格したものを「まだ投稿していない先頭」に1本おきに差し込む
4. 分析メモを state/main_writer_notes.md に残す
環境変数: Claude認証（OIDC または ANTHROPIC_API_KEY）, MAIN_MODEL（省略時 claude-sonnet-5-5）, DRY_RUN=1
"""
import json
import os
import re
import sys

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import claude_auth  # noqa: E402
from common import ROOT, now_jst, summary  # noqa: E402
from travel_writer import read_blocks, write_blocks, first_unposted  # noqa: E402

POSTS = os.path.join(ROOT, "posts.txt")
NOTES = os.path.join(ROOT, "state", "main_writer_notes.md")
NG = ["必ず", "絶対", "確実", "誰でも", "保証", "稼げ", "儲か", "月収", "年収", "ムアライフ", "MWR", "FIRE",
      "ネットワーク", "投資", "不労所得", "旅行", "マイル", "http", "lin.ee", "半額"]

SYSTEM = """あなたは、あらいたかひで（LEAPS KINGDOM.運営・交流会「笑縁LIVE」主催）のThreads投稿担当です。
目的：共感とコメントを集めてフォロワーを増やし、オンライン交流会「笑縁LIVE」（無料）や
KINGDOMの公式LINEに来てもらうこと。

【入力】直近の投稿と、その反応（表示・いいね・コメント）、本人の実話がわかる過去の投稿。

【やること】
1. 伸びた投稿と伸びなかった投稿を見比べ、伸びた理由（書き出し・テーマ・長さ・問いかけ等）を短く分析する
2. その分析を生かして、新しい投稿を14本作る。同じ書き出し・同じ言い回しの繰り返しは避け、新鮮さを出す
   ・朝 4本：AI司令室（NEXT.・REN・BUSHINというAIの部下3人と仕事をしている話。AIで時間を作って人に会う）
   ・昼 5本：気づき・ご縁・人とのつながりの話（短めで、最後に軽い問いかけを入れるとよい）
   ・夜 5本：本人の実話（【】で始める）か、笑縁LIVE／KINGDOMへの誘い
     誘いの投稿の最後は「コメントに「ご縁」とだけ書いてね。案内を送ります。」
     または「興味ある人は、コメントに「仕組み」と書いてね。」のどちらか（14本中3〜4本まで）

【絶対のルール】
・実話は、入力の過去の投稿に書かれている事実だけを使う。新しい出来事・数字・人物を作らない
・収入や効果を約束しない（「稼げる」「必ず」「誰でも」などは書かない）
・旅行、マイル、ムアライフ、FIRE、投資、ネットワークビジネスの話は書かない
・本文にURLやリンクは入れない。ハッシュタグも入れない
・1本80〜400文字。口調はやわらかく、関西弁が少しまざる本音のトーン。絵文字は0〜1個

【出力】次のJSONだけ（前後に説明なし。本文中は半角の " を使わず「」を使う。改行は \\n）
{"analysis": "伸びた型・伸びなかった型の分析（日本語・200文字以内）",
 "posts": [14件 {"slot": "朝|昼|夜", "text": "本文"}]}
"""


def ask(user):
    url = "https://api.anthropic.com/v1/messages"
    hdr = {**claude_auth.headers(), "anthropic-version": "2023-06-01", "content-type": "application/json"}
    model = os.environ.get("MAIN_MODEL", "claude-sonnet-5-5")
    r = requests.post(url, headers=hdr, timeout=900, json={
        "model": model, "max_tokens": 12000, "system": SYSTEM,
        "messages": [{"role": "user", "content": user}]})
    if r.status_code != 200:
        raise RuntimeError(f"Claudeへの問い合わせに失敗: {r.status_code} {r.text[:500]}")
    text = "".join(b.get("text", "") for b in r.json()["content"] if b.get("type") == "text")
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise RuntimeError(f"答えにJSONが見つかりませんでした: {text[-400:]}")
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        r = requests.post(url, headers=hdr, timeout=600, json={
            "model": model, "max_tokens": 12000,
            "messages": [{"role": "user", "content": "次の壊れたJSONを、文章は1文字も変えずに正しいJSONに直して、"
                          "JSONだけを出力してください。\n\n" + m.group(0)}]})
        fixed = "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")
        return json.loads(re.search(r"\{.*\}", fixed, re.S).group(0))


def build_input(parts):
    import post
    by_pid = {}
    for p in parts:
        text, _ = post.split_slot(p)
        by_pid[post.post_id(text)] = text
    media_to_text = {}
    st = os.path.join(ROOT, "state", "posted.tsv")
    if os.path.exists(st):
        for row in open(st, encoding="utf-8"):
            c = row.rstrip("\n").split("\t")
            if len(c) >= 5 and c[0] in by_pid:
                media_to_text[c[4]] = by_pid[c[0]]
    ins = json.load(open(os.path.join(ROOT, "state", "insights.json"), encoding="utf-8"))
    rows = []
    for p in sorted(ins.get("posts", []), key=lambda x: -(x.get("views") or 0)):
        body = media_to_text.get(p.get("id"), p.get("head", ""))
        rows.append(f"■表示{p.get('views')}・いいね{p.get('likes')}・コメント{p.get('replies')}（{p.get('slot')}）\n{body}")
    stories = [post.split_slot(p)[0] for p in parts if "【" in post.split_slot(p)[0]][:25]
    return ("【直近の投稿と反応（表示の多い順）】\n\n" + "\n\n".join(rows)
            + "\n\n【本人の実話がわかる過去の投稿（事実はここからだけ使う）】\n\n" + "\n\n---\n\n".join(stories))


def main():
    dry = os.environ.get("DRY_RUN") == "1"
    os.environ["PLATFORM"] = "threads"
    head, parts = read_blocks(POSTS)
    data = ask(build_input(parts))
    existing = {p.split("\n")[-1][:20] for p in parts} | {p.strip().split("\n")[0] for p in parts}
    new = []
    for p in data.get("posts", []):
        t, slot = (p.get("text") or "").strip(), p.get("slot")
        if slot not in ("朝", "昼", "夜") or not (40 <= len(t) <= 480) or any(w in t for w in NG):
            continue
        if t.split("\n")[0] in existing:
            continue
        new.append(f"［{slot}］\n{t}")
    i = first_unposted(parts, "state/posted.tsv", "threads")
    rest, merged = parts[i:], []
    for k in range(max(len(rest), len(new))):
        if k < len(new):
            merged.append(new[k])
        if k < len(rest):
            merged.append(rest[k])
    parts = parts[:i] + merged
    msg = f"🧠 メインのThreadsに新しい投稿を{len(new)}本作り足しました（分析：{data.get('analysis', '')[:120]}）"
    if dry:
        print(msg)
        print("\n\n".join(new[:3]))
        return
    write_blocks(POSTS, head, parts)
    with open(NOTES, "a", encoding="utf-8") as f:
        f.write(f"\n## {now_jst().date().isoformat()}\n- 分析：{data.get('analysis', '')}\n- 追加：{len(new)}本\n")
    summary(msg)


if __name__ == "__main__":
    main()
