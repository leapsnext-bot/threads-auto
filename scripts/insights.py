"""Threadsの反応データを集める（毎朝）

state/posted.tsv の直近の投稿について、表示・いいね・返信・リポスト・引用を読み、
フォロワー数とあわせて state/insights.json に保存する。王国司令室の朝の更新がこれを読む。

Metaのアプリに「threads_manage_insights」の権限がないと読めない。そのときは理由を書いて保存する。
環境変数: THREADS_TOKEN
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, now_jst, summary, threads_get  # noqa: E402

POSTED = os.path.join(ROOT, os.environ.get("INSIGHTS_POSTED", "state/posted.tsv"))
OUT = os.path.join(ROOT, os.environ.get("INSIGHTS_OUT", "state/insights.json"))
METRICS = "views,likes,replies,reposts,quotes"
LOOKBACK = 21  # 直近7日分（1日3本）


def value(item):
    if "total_value" in item:
        return item["total_value"].get("value", 0)
    vals = item.get("values") or [{}]
    return vals[-1].get("value", 0)


def texts_by_id():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import post
    out = {}
    for raw in post.load_posts():
        text, _ = post.split_slot(raw)
        out[post.post_id(text)] = text
    return out


def main():
    token = os.environ.get("THREADS_TOKEN")
    result = {"updatedAt": now_jst().isoformat(), "platform": "threads", "posts": [], "error": None}
    if not token:
        result["error"] = "Threadsの鍵が登録されていません"
    else:
        rows = []
        with open(POSTED, encoding="utf-8") as f:
            for line in f:
                p = line.rstrip("\n").split("\t")
                if len(p) >= 5 and p[4].isdigit():
                    rows.append(p)
        texts = texts_by_id()
        try:
            me = threads_get("me/threads_insights", token, metric="followers_count").get("data", [])
            result["followers"] = value(me[0]) if me else None
        except RuntimeError as e:
            result["followers"] = None
            result["error"] = f"フォロワー数が読めません（反応を読む権限が必要かもしれません）: {str(e)[:200]}"
        for pid, day, slot, num, media_id in [r[:5] for r in rows[-LOOKBACK:]]:
            text = texts.get(pid, "")
            item = {"date": day, "slot": slot, "number": int(num), "id": media_id,
                    "head": (text.split("\n")[0] if text else "（画像投稿など）")[:40]}
            try:
                data = threads_get(f"{media_id}/insights", token, metric=METRICS).get("data", [])
                item.update({d["name"]: value(d) for d in data})
            except RuntimeError as e:
                result["error"] = f"投稿の反応が読めません（Metaのアプリに threads_manage_insights の権限が必要です）: {str(e)[:200]}"
                break
            result["posts"].append(item)
    P = result["posts"]
    result["totals"] = {k: sum(p.get(k, 0) for p in P) for k in ("views", "likes", "replies", "reposts", "quotes")}
    score = lambda p: p.get("likes", 0) * 3 + p.get("replies", 0) * 4 + p.get("reposts", 0) * 5 + p.get("quotes", 0) * 5 + p.get("views", 0) / 100
    result["top"] = sorted(P, key=score, reverse=True)[:3]
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    if result["error"]:
        summary("⚠️ " + result["error"])
    t = result["totals"]
    summary(f"📊 直近{len(P)}本：表示{t['views']}・いいね{t['likes']}・返信{t['replies']}・リポスト{t['reposts']}　フォロワー{result.get('followers')}")


if __name__ == "__main__":
    main()
