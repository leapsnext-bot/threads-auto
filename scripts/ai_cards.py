"""AI司令室シリーズのカード画像を作る

posts.txt の［朝］の投稿（AI司令室）のうち、まだ投稿していないものについて、
1行目〜最初の段落を大きく載せた紺×金のカード画像を images/cards/<投稿ID>.png に作る。
post.py は、この画像があればThreadsに画像付きで投稿する（Xは文字だけ）。

使い方: python scripts/ai_cards.py   （すでにある画像は作り直さない。--force で作り直し）
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from image_post import GOLD, H, NAVY_BOTTOM, NAVY_TOP, W, WHITE, font, wrap  # noqa: E402
import post  # noqa: E402

CARD_DIR = os.path.join(post.ROOT, "images", "cards")
CYAN = (95, 212, 232)


def headline(text):
    para = text.strip().split("\n\n")[0]
    lines = [l for l in para.split("\n") if l.strip()]
    return "\n".join(lines[:3])


def make(text, path, kind="ai"):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(NAVY_TOP, NAVY_BOTTOM)))
    # 司令室らしいレーダーの円（うすく）
    cx, cy = W // 2, H // 2 + 40
    for r in (180, 300, 420):
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(40, 70, 120), width=2)
    d.line([(60, cy), (W - 60, cy)], fill=(40, 70, 120), width=1)
    d.line([(cx, 200), (cx, H - 200)], fill=(40, 70, 120), width=1)
    d.rectangle([40, 40, W - 40, H - 40], outline=GOLD, width=3)
    d.rectangle([54, 54, W - 54, H - 54], outline=(120, 100, 60), width=1)

    lab = font(40, "Bold")
    label, s, cta = {
        "ai": ("AI司令室", "NEXT.・REN・BUSHIN　AIの部下3人の話", "AIで時間をつくって、人に会いに行く。"),
        "goen": ("笑縁LIVE", "オンライン交流会・参加無料", "コメントに「ご縁」で案内が届きます"),
        "shikumi": ("LEAPS KINGDOM.", "AIと人で、仕組みをつくる", "コメントに「仕組み」で案内が届きます"),
    }[kind]
    d.text(((W - d.textlength(label, font=lab)) / 2, 105), label, font=lab, fill=GOLD)
    sub = font(28, "Medium")
    d.text(((W - d.textlength(s, font=sub)) / 2, 165), s, font=sub, fill=CYAN)
    d.line([(W / 2 - 60, 220), (W / 2 + 60, 220)], fill=GOLD, width=2)

    body = headline(text)
    top, bottom, max_w = 280, H - 260, W - 200
    chosen = None
    for size in range(84, 43, -2):
        fnt = font(size)
        lines = wrap(d, body, fnt, max_w)
        lh = int(size * 1.55)
        if lh * len(lines) > bottom - top:
            continue
        if chosen is None:
            chosen = (fnt, lines, lh)
        if not any(0 < len(l) <= 3 for l in lines):  # 「た。」だけの行を避ける
            chosen = (fnt, lines, lh)
            break
    fnt, lines, lh = chosen or (fnt, lines, lh)
    y = top + (bottom - top - lh * len(lines)) / 2
    for line in lines:
        d.text(((W - d.textlength(line, font=fnt)) / 2, y), line, font=fnt, fill=WHITE)
        y += lh

    tag = font(30, "Medium")
    t = cta
    d.text(((W - d.textlength(t, font=tag)) / 2, H - 215), t, font=tag, fill=WHITE)
    foot = font(28, "Medium")
    sig = "あらいたかひで｜LEAPS KINGDOM.運営"
    d.line([(W / 2 - 60, H - 160), (W / 2 + 60, H - 160)], fill=GOLD, width=2)
    d.text(((W - d.textlength(sig, font=foot)) / 2, H - 140), sig, font=foot, fill=GOLD)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path, "PNG", optimize=True)


def main():
    force = "--force" in sys.argv
    done = {row[0] for row in post.load_state()} if os.path.exists(post.STATE_FILE) else set()
    made = 0
    for raw in post.load_posts():
        text, want = post.split_slot(raw)
        if "コメントに「ご縁」" in text:
            kind = "goen"
        elif "コメントに「仕組み」" in text:
            kind = "shikumi"
        elif want == "朝":
            kind = "ai"
        else:
            continue
        pid = post.post_id(text)
        if pid in done:
            continue
        path = os.path.join(CARD_DIR, f"{pid}.png")
        if os.path.exists(path) and not force:
            continue
        make(text, path, kind)
        made += 1
        print("作成:", path, "／", text.splitlines()[0])
    print(f"{made}枚作りました")


if __name__ == "__main__":
    main()
