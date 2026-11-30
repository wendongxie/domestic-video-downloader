import hashlib
import re
from urllib.parse import urlsplit


def video_name(info, url, sanitize, strip_hashtags=False):
    host = urlsplit(url).hostname or ""
    extractor = str(info.get("extractor_key") or info.get("extractor") or "").lower()
    platforms = (
        ("YouTube", "youtube", ("youtube.com", "youtu.be")),
        ("B站", "bilibili", ("bilibili.com", "b23.tv")),
        ("抖音", "douyin", ("douyin.com", "iesdouyin.com")),
        ("X", "twitter", ("x.com", "twitter.com")),
        ("TikTok", "tiktok", ("tiktok.com",)),
        ("Instagram", "instagram", ("instagram.com",)),
    )
    platform = next(
        (name for name, key, domains in platforms
         if extractor.startswith(key) or any(
             host == domain or host.endswith("." + domain) for domain in domains)),
        host or "视频",
    )
    platform = sanitize(platform)[:40].rstrip(" .")
    title = sanitize(str(info.get("title") or ""), strip_hashtags=strip_hashtags)
    author_only = re.fullmatch(r"video by (.+)", title, re.IGNORECASE)
    if title.casefold() in {"video", "untitled", "视频", "无标题"} or author_only:
        description = str(info.get("description") or "").strip()
        line = re.split(r"[。！？!?\n]", description, maxsplit=1)[0]
        summary = sanitize(line, strip_hashtags=True)
        author = str(info.get("uploader") or (author_only[1] if author_only else ""))
        label = summary if summary.casefold() not in {"video", "untitled", "视频", "无标题"} else author
        video_id = str(info.get("id") or hashlib.sha256(url.encode("utf-8")).hexdigest()[:12])
        identifier = sanitize(video_id)[:40].rstrip(" .")
        prefix = platform + " - "
        if label:
            label = sanitize(label)[:120 - len(prefix) - len(identifier) - 3].rstrip(" .")
        return prefix + (label + " - " if label else "") + identifier
    return (platform + " - " + title)[:120].rstrip(" .")
