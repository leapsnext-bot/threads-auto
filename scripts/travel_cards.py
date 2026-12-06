"""旅行の裏技（@tabino_urawaza）の投稿に付けるカード画像を作る

posts_travel.txt のまだ投稿していない投稿について、1行目〜最初の段落を大きく載せた画像を
images/cards/<投稿ID>.png に作る。post.py は画像があればThreadsに画像付きで投稿する。
使い方: python scripts/travel_cards.py   （--force で作り直し）
"""
import os
import sys

os.environ.setdefault("POSTS_FILE", "posts_travel.txt")
os.environ.setdefault("STATE_FILE", "state/travel_posted.tsv")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from image_post import H, W, font, wrap  # noqa: E402
import post  # noqa: E402

CARD_DIR = os.path.join(post.ROOT, "images", "cards")
TOP, BOTTOM = (8, 33, 64), (6, 92, 112)      # 夜空の紺 → 海の青緑
GOLD, CREAM, WHITE, INK = (240, 196, 80), (255, 246, 220), (255, 255, 255), (20, 30, 50)


def headline(text):
    para = text.strip().split("\n\n")[0]
    body = "\n".join([l for l in para.split("\n") if l.strip()][:4])
    if len(body) > 60:  # 長すぎる1段落目は、最初の文で切る
        cut = max(body.rfind(c, 0, 60) for c in "。！？")
        body = body[:cut + 1] if cut > 10 else body[:58] + "…"
    return body


def make(text, path):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(TOP, BOTTOM)))
    # 飛行機の軌跡（点線の弧）
    import math
    for i in range(0, 60):
        a = math.pi * (1.05 + i / 75)
        x, y = W / 2 + 470 * math.cos(a), 330 + 210 * math.sin(a)
        if i % 2 == 0:
            d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(120, 190, 210))
    d.rounded_rectangle([40, 40, W - 40, H - 40], radius=36, outline=GOLD, width=4)

    lab = font(42, "Bold")
    label = "旅行の裏技"
    lw = d.textlength(label, font=lab)
    d.rounded_rectangle([(W - lw) / 2 - 36, 92, (W + lw) / 2 + 36, 158], radius=33, fill=GOLD)
    d.text(((W - lw) / 2, 99), label, font=lab, fill=INK)
    sub = font(30, "Medium")
    s = "飛行機・新幹線・ホテルを“知ってる人だけ”お得に"
    d.text(((W - d.textlength(s, font=sub)) / 2, 185), s, font=sub, fill=CREAM)

    body = headline(text)
    top, bottom, max_w = 270, H - 300, W - 190
    chosen = None
    for size in range(84, 43, -2):
        fnt = font(size, "Bold")
        lines = wrap(d, body, fnt, max_w)
        lh = int(size * 1.5)
        if lh * len(lines) > bottom - top:
            continue
        if chosen is None:
            chosen = (fnt, lines, lh)
        if not any(0 < len(l) <= 3 for l in lines):
            chosen = (fnt, lines, lh)
            break
    if chosen is None:
        fnt = font(44, "Bold")
        lines = wrap(d, body, fnt, max_w)[: (bottom - top) // 66]
        chosen = (fnt, lines, 66)
    fnt, lines, lh = chosen
    y = top + (bottom - top - lh * len(lines)) / 2
    for line in lines:
        d.text(((W - d.textlength(line, font=fnt)) / 2, y), line, font=fnt, fill=WHITE)
        y += lh

    # LINEへの案内（金色のボタン）
    cta = font(40, "Bold")
    c = "コメントに「裏技」で無料LINEへ"
    cw = d.textlength(c, font=cta)
    d.rounded_rectangle([(W - cw) / 2 - 50, H - 250, (W + cw) / 2 + 50, H - 160], radius=45, fill=GOLD)
    d.text(((W - cw) / 2, H - 236), c, font=cta, fill=INK)
    foot = font(26, "Medium")
    sig = "@tabino_urawaza｜運営：あらいたかひで"
    d.text(((W - d.textlength(sig, font=foot)) / 2, H - 120), sig, font=foot, fill=CREAM)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path, "PNG", optimize=True)


def main():
    force = "--force" in sys.argv
    done = {row[0] for row in post.load_state()} if os.path.exists(post.STATE_FILE) else set()
    made = 0
    for raw in post.load_posts():
        text, _ = post.split_slot(raw)
        pid = post.post_id(text)
        if pid in done:
            continue
        path = os.path.join(CARD_DIR, f"{pid}.png")
        if os.path.exists(path) and not force:
            continue
        make(text, path)
        made += 1
    print(f"{made}枚作りました")


if __name__ == "__main__":
    main()
