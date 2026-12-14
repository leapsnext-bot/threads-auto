"""定時投稿スクリプト（Threads・X 共通）

投稿リストの上から順に、まだ投稿していないものを1本だけ投稿する。
投稿済みの記録は state/ のファイルに残す（同じ時間帯に2回投稿しないためのチェックにも使う）。

環境変数:
  PLATFORM       … threads（初期値）または x
  POSTS_FILE     … 投稿リスト（初期値 posts.txt）
  STATE_FILE     … 投稿記録（初期値 state/posted.tsv）
  THREADS_TOKEN  … Threadsの鍵
  X_API_KEY / X_API_SECRET / X_ACCESS_TOKEN / X_ACCESS_SECRET … Xの鍵
  DRY_RUN=1      … 実際には投稿せず、次に出る投稿を表示するだけ
  FORCE=1        … 同じ時間帯にすでに投稿していても投稿する（手動実行用）
"""
import hashlib
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, now_jst, summary, threads_publish, x_length, x_publish  # noqa: E402
from media_post import check_images, load_media_posts, prepare_media_post  # noqa: E402

PLATFORM = os.environ.get("PLATFORM", "threads")
POSTS_FILE = os.path.join(ROOT, os.environ.get("POSTS_FILE", "posts.txt"))
STATE_FILE = os.path.join(ROOT, os.environ.get("STATE_FILE", "state/posted.tsv"))
PENDING_MEDIA = "pending-media"
LOW_STOCK = 9  # 残りがこれ以下になったら知らせる
NAME = {"threads": "Threads", "x": "X"}[PLATFORM]


def load_posts():
    with open(POSTS_FILE, encoding="utf-8") as f:
        text = f.read()
    posts, current = [], None
    for line in text.splitlines():
        if re.match(r"^【\d+】", line.strip()):
            if current is not None:
                posts.append("\n".join(current).strip())
            current = []
        elif current is not None:
            current.append(line)
    if current is not None:
        posts.append("\n".join(current).strip())
    return [p for p in posts if p]


SLOT_MARK = {"［朝］": "朝", "［昼］": "昼", "［夜］": "夜"}


def split_slot(post):
    """本文の1行目が［朝］［昼］［夜］なら、その時間帯専用の投稿として扱う（印は投稿しない）"""
    first, _, rest = post.partition("\n")
    if first.strip() in SLOT_MARK:
        return rest.strip(), SLOT_MARK[first.strip()]
    return post, None


def post_id(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def record_id(text, campaign):
    return post_id("media:" + campaign["id"]) if campaign else post_id(text)


def too_long(text):
    if PLATFORM == "x":
        return x_length(text) > 280, f"Xの数え方で{x_length(text)}（上限280、日本語は1文字＝2）"
    return len(text) > 500, f"{len(text)}文字（上限500）"


def load_state():
    rows = []
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, encoding="utf-8") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                if len(parts) >= 3:
                    rows.append(parts)
    return rows


def slot_of(now):
    # GitHubが遅れて0〜5時に動いたときも「前の日の夜」として扱う（深夜に投稿がずれないように）
    h = now.hour
    if 5 <= h < 10:
        return "朝"
    if 10 <= h < 16:
        return "昼"
    return "夜"


def day_of(now):
    """5時で日付を切り替える（0〜5時は前の日の扱い）"""
    from datetime import timedelta
    return (now - timedelta(hours=5)).strftime("%Y-%m-%d")


def keys_ready():
    if PLATFORM == "x":
        return all(os.environ.get(k) for k in ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_SECRET"))
    return bool(os.environ.get("THREADS_TOKEN"))


def append_state(row, result):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(STATE_FILE, "a", encoding="utf-8") as f:
        f.write(f"{row}\t{result}\n")


def publish_media(text, campaign, images, row):
    publish = prepare_media_post(PLATFORM, text, campaign, images)
    append_state(row, PENDING_MEDIA)
    # Persist the claim before the public POST. A lost API response or a failed
    # final state push must not send the same campaign again on the next run.
    state_path = os.path.relpath(STATE_FILE, ROOT)
    subprocess.run(["bash", "scripts/save_state.sh", f"{NAME}の画像投稿を確保", state_path],
                   cwd=ROOT, check=True)
    try:
        media_id = publish()
    except Exception:
        summary(f"⚠️ {NAME}の画像投稿は結果確認が必要です。重複防止のため、この投稿は自動で再送しません。")
        raise
    with open(STATE_FILE, encoding="utf-8") as f:
        lines = f.readlines()
    pending_line = f"{row}\t{PENDING_MEDIA}\n"
    if pending_line not in lines:
        raise RuntimeError("投稿結果を確認しましたが、確保した記録が見つかりません。")
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        f.writelines(f"{row}\t{media_id}\n" if line == pending_line else line for line in lines)
    return media_id


def card_url(text):
    """AI司令室などのカード画像（images/cards/<投稿ID>.png）があれば、その公開URLを返す"""
    path = os.path.join(ROOT, "images", "cards", f"{post_id(text)}.png")
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not os.path.exists(path) or not repo:
        return None
    return f"https://raw.githubusercontent.com/{repo}/main/images/cards/{post_id(text)}.png"


def topic_tag_for(slot):
    """TOPIC_TAGS（例：朝=AI活用,昼=人脈づくり,夜=ひとり起業）から、その時間帯のトピックタグを返す"""
    for part in os.environ.get("TOPIC_TAGS", "").split(","):
        key, _, tag = part.partition("=")
        if key.strip() == slot and tag.strip():
            return tag.strip()
    return None


def publish_threads(text, tag=None):
    token = os.environ["THREADS_TOKEN"]
    url = card_url(text)
    if url:
        try:
            return threads_publish(token, text, image_url=url, topic_tag=tag)
        except RuntimeError as e:
            if "下書きの作成に失敗" not in str(e):
                raise
            summary(f"⚠️ 画像付きの投稿ができなかったので、文字だけで投稿します（{e}）")
    return threads_publish(token, text, topic_tag=tag)


def main():
    dry = os.environ.get("DRY_RUN") == "1"
    force = os.environ.get("FORCE") == "1"
    now = now_jst()
    today = day_of(now)
    slot = slot_of(now)

    slots = {}
    # 画像付きの特別投稿（media-posts.json）は、メインのアカウントだけで使う
    posts = [] if os.environ.get("USE_MEDIA_POSTS") == "0" else load_media_posts(PLATFORM)
    for raw in load_posts():
        text, want = split_slot(raw)
        posts.append((text, None))
        slots[len(posts) - 1] = want
    for i, (p, _) in enumerate(posts, 1):
        bad, detail = too_long(p)
        if bad:
            summary(f"❌ {i}番目の投稿が長すぎます：{detail}")
            sys.exit(1)

    state = load_state()
    done = {row[0] for row in state}
    if not force and not dry and any(r[1] == today and r[2] == slot for r in state):
        summary(f"⏭ 今日の{slot}の{NAME}投稿はもう済んでいるので、今回はお休みします。")
        return

    remaining = [(i, text, campaign) for i, (text, campaign) in enumerate(posts)
                 if record_id(text, campaign) not in done]
    if not remaining:
        summary(f"⚠️ {NAME}の投稿ストックがなくなりました。投稿リストに追加してください。")
        sys.exit(1)
    # ［朝］［昼］［夜］の印がある投稿は、その時間帯にだけ出す
    fits = [r for r in remaining if slots.get(r[0]) in (None, slot)]
    if not fits:
        if not (force or dry):
            summary(f"⏭ 今の時間帯（{slot}）に出す投稿がないので、今回はお休みします。")
            return
        fits = remaining

    idx, text, campaign = fits[0]
    number = idx + 1
    images = check_images(campaign) if campaign else []
    if dry:
        media = "\n画像 " + str(len(images)) + "枚\n" + "\n".join(images) if images else ""
        summary(f"🧪 お試しモード（{NAME}には投稿しません）\n次に出るのは {number}番:\n\n{text}{media}\n\n残り {len(remaining)}本")
        return

    if not keys_ready():
        if force:
            summary(f"❌ {NAME}の鍵がGitHubに登録されていません。")
            sys.exit(1)
        summary(f"⏸ {NAME}の鍵がまだ登録されていないので、投稿はお休みしています。")
        return

    row = f"{record_id(text, campaign)}\t{today}\t{slot}\t{number}"
    if campaign:
        media_id = publish_media(text, campaign, images, row)
    else:
        media_id = publish_threads(text, topic_tag_for(slot)) if PLATFORM == "threads" else x_publish(text)
        append_state(row, media_id)
        # 投稿のすぐ下に、自分でLINEなどの案内を返信する（SELF_REPLY が設定されているアカウントだけ）
        self_reply = os.environ.get("SELF_REPLY", "").strip()
        if self_reply and PLATFORM == "threads":
            try:
                threads_publish(os.environ["THREADS_TOKEN"], self_reply, reply_to_id=media_id)
                summary("💬 投稿の下に案内の返信を付けました")
            except RuntimeError as e:
                summary(f"⚠️ 案内の返信は付けられませんでした（投稿はできています）: {str(e)[:200]}")

    left = len(remaining) - 1
    summary(f"✅ {today} {slot}：{NAME}に{number}番を投稿しました（投稿ID: {media_id}）。残り {left}本")
    if left <= LOW_STOCK:
        summary(f"⚠️ {NAME}のストックが残り{left}本です。そろそろ次の分を作りましょう。")


if __name__ == "__main__":
    main()
