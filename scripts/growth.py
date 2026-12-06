"""毎朝の「伸び」の記録

state/insights.json（メインのThreads）・state/travel_insights.json（旅行アカウント）・
Xのフォロワー数を1日1行で state/growth.tsv に残し、前日比・7日前比を state/growth.json にまとめる。
王国司令室の朝の更新がこれを読む。
環境変数: X_API_KEY ほか（Xのフォロワー数を読むため。無ければXは「確認中」）
"""
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, now_jst, summary, x_request  # noqa: E402

TSV = os.path.join(ROOT, "state", "growth.tsv")
OUT = os.path.join(ROOT, "state", "growth.json")
COLS = ["date", "threads_followers", "threads_views7d", "threads_likes7d", "threads_replies7d",
        "travel_followers", "travel_views7d", "travel_likes7d", "travel_replies7d",
        "x_followers", "x_posts"]
LABEL = {"threads_followers": "Threads（メイン）フォロワー", "travel_followers": "Threads（旅行）フォロワー",
         "x_followers": "Xフォロワー", "threads_views7d": "メイン 直近7日の表示",
         "travel_views7d": "旅行 直近7日の表示"}


def load(name):
    path = os.path.join(ROOT, "state", name)
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def num(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def main():
    today = now_jst().strftime("%Y-%m-%d")
    main_ins, travel = load("insights.json"), load("travel_insights.json")
    row = {"date": today,
           "threads_followers": main_ins.get("followers"),
           "threads_views7d": (main_ins.get("totals") or {}).get("views"),
           "threads_likes7d": (main_ins.get("totals") or {}).get("likes"),
           "threads_replies7d": (main_ins.get("totals") or {}).get("replies"),
           "travel_followers": travel.get("followers"),
           "travel_views7d": (travel.get("totals") or {}).get("views"),
           "travel_likes7d": (travel.get("totals") or {}).get("likes"),
           "travel_replies7d": (travel.get("totals") or {}).get("replies"),
           "x_followers": None, "x_posts": None}
    if os.environ.get("X_API_KEY"):
        try:
            m = x_request("GET", "https://api.x.com/2/users/me",
                          params={"user.fields": "public_metrics"})["data"]["public_metrics"]
            row["x_followers"], row["x_posts"] = m.get("followers_count"), m.get("tweet_count")
        except RuntimeError as e:
            summary(f"⚠️ Xのフォロワー数が読めませんでした: {str(e)[:200]}")

    rows = []
    if os.path.exists(TSV):
        with open(TSV, encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f, delimiter="\t") if r["date"] != today]
    rows.append({k: ("" if row[k] is None else row[k]) for k in COLS})
    with open(TSV, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, delimiter="\t")
        w.writeheader()
        w.writerows(rows)

    def ago(n):
        return rows[-1 - n] if len(rows) > n else None

    out = {"updatedAt": now_jst().isoformat(), "today": {}, "lines": []}
    for k in COLS[1:]:
        now = num(rows[-1].get(k))
        d1 = ago(1)
        d7 = ago(7)
        out["today"][k] = {"value": now,
                           "vsYesterday": (now - num(d1[k])) if d1 and now is not None and num(d1[k]) is not None else None,
                           "vsWeek": (now - num(d7[k])) if d7 and now is not None and num(d7[k]) is not None else None}
    for k, lab in LABEL.items():
        t = out["today"][k]
        if t["value"] is None:
            out["lines"].append(f"{lab}：確認中")
            continue
        s = f"{lab}：{t['value']:,}"
        if t["vsYesterday"] is not None:
            s += f"（前日比 {t['vsYesterday']:+,}"
            s += f"・7日前比 {t['vsWeek']:+,}）" if t["vsWeek"] is not None else "）"
        out["lines"].append(s)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    summary("📈 今日の伸び\n" + "\n".join(out["lines"]))


if __name__ == "__main__":
    main()
