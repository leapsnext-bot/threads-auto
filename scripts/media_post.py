"""Prepare image attachments before publishing a scheduled post."""
import base64
import json
import os
import time
from pathlib import Path
from urllib.parse import quote

import requests

from common import ROOT, THREADS_API, threads_get, x_request


def load_media_posts(platform):
    config = Path(ROOT, "media-posts.json")
    if not config.exists():
        return []
    posts = []
    for item in json.loads(config.read_text(encoding="utf-8")):
        if platform in item:
            posts.append((item[platform], item))
    return posts


def check_images(item):
    root = Path(ROOT, "images").resolve()
    images = item["images"]
    if not 2 <= len(images) <= 4 or len(images) != len(set(images)):
        raise ValueError("画像を2〜4枚、重複せずに指定してください。")
    for name in images:
        path = Path(ROOT, name).resolve()
        if not path.is_relative_to(root) or path.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
            raise ValueError("images/ 内のJPGまたはPNGを指定してください。")
        if not path.is_file() or not 0 < path.stat().st_size <= 5_000_000:
            raise ValueError(f"画像が存在しないか、5 MBを超えています: {name}")
    return images


def threads_post(path, token, **fields):
    response = requests.post(f"{THREADS_API}/{path}", data={**fields, "access_token": token}, timeout=60)
    if not response.ok:
        error_code = response.json().get("error", {}).get("code", "unknown") if "json" in response.headers.get("Content-Type", "") else "unknown"
        raise RuntimeError(f"Threads API: HTTP {response.status_code}、エラー {error_code}（{path}）")
    return response.json()["id"]


def wait_for_threads(ids, token):
    remaining = list(ids)
    for attempt in range(5):
        if attempt:
            time.sleep(60)
        pending = []
        for item in remaining:
            result = threads_get(item, token, fields="status,error_message")
            if result["status"] == "IN_PROGRESS":
                pending.append(item)
            elif result["status"] != "FINISHED":
                raise RuntimeError(f"Threadsの画像処理: {result['status']} {result.get('error_message', '')}")
        if not pending:
            return
        remaining = pending
    raise RuntimeError("Threadsで画像の処理が時間内に完了しませんでした。")


def prepare_media_post(platform, text, item, images):
    """Upload images and return the single publish operation, which is still uncalled."""
    if platform == "x":
        ids = []
        for name in images:
            content = base64.b64encode(Path(ROOT, name).read_bytes()).decode("ascii")
            result = x_request("POST", "https://api.x.com/2/media/upload", json_body={
                "media": content, "media_category": "tweet_image",
            })["data"]
            if result.get("processing_info", {}).get("state", "succeeded") != "succeeded":
                raise RuntimeError(f"Xで画像の処理が完了していません: {name}")
            ids.append(result["id"])
        body = {"text": text, "media": {"media_ids": ids}}
        if item.get("made_with_ai"):
            body["made_with_ai"] = True
        return lambda: x_request("POST", "https://api.x.com/2/tweets", json_body=body)["data"]["id"]

    token = os.environ["THREADS_TOKEN"]
    base = f"https://raw.githubusercontent.com/{os.environ['GITHUB_REPOSITORY']}/{os.environ['GITHUB_SHA']}"
    children = [threads_post("me/threads", token, media_type="IMAGE", is_carousel_item="true",
                             image_url=f"{base}/{quote(name, safe='/')}") for name in images]
    wait_for_threads(children, token)
    parent = {"media_type": "CAROUSEL", "children": ",".join(children), "text": text}
    if item.get("made_with_ai"):
        parent["is_made_with_ai"] = "true"
    creation = threads_post("me/threads", token, **parent)
    wait_for_threads([creation], token)
    return lambda: threads_post("me/threads_publish", token, creation_id=creation)
