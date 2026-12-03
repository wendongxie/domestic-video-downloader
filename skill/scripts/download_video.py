#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
国内外主流视频网站下载神器 - 通用下载脚本

用法:
    python download_video.py "<视频链接>" [--out 保存目录] [--quality 720|1080|best]

特性:
    - 站点自动分流: 抖音走社区补丁版(可选), 其余走原版 yt-dlp + EJS 挑战求解
    - URL 清洗: 去掉 IG/X/TikTok 分享链接的追踪参数, 规避匿名限流
    - 单次请求: --write-info-json 拿标题, 避免二次请求触发限流
    - 网络重试: 15 次重试 + 2 秒退避 + 并发 2, 抗偶发断线
    - 文件名规范: 去掉问号/引号/中文标点等网盘和 Windows 处理不了的字符

成功时 stdout 打印一行 JSON: {"ok": true, "file": ..., "size_mb": ..., "title": ...}
失败时 stdout 打印一行 JSON: {"ok": false, "error": "中文原因"}
"""
import os
import re
import sys
import json
import glob
import time
import html
import shutil
import argparse
import subprocess
import urllib.parse

from video_naming import video_name

# ---------------- 配置 ----------------
# yt-dlp 命令前缀, 可用环境变量覆盖为 python 解释器路径
PY = os.environ.get("PYTHON_BIN", sys.executable)

# 抖音补丁版目录: 装了就设 DOUYIN_YTDLP_DIR 指向它, 没装也能用(会尝试原版)
DOUYIN_PATCH_DIR = os.environ.get("DOUYIN_YTDLP_DIR", "")

# 720p H.264 + 中文原声, 逐级回退
FORMAT_720 = (
    "bv*[height<=720][vcodec^=avc1][ext=mp4]+ba[ext=m4a][language*=zh]/"
    "bv*[height<=720][vcodec^=avc1][ext=mp4]+ba[ext=m4a]/"
    "bv*[height<=720]+ba[ext=m4a]/best[ext=mp4][height<=720]/best"
)
FORMAT_1080 = (
    "bv*[height<=1080][vcodec^=avc1][ext=mp4]+ba[ext=m4a][language*=zh]/"
    "bv*[height<=1080][vcodec^=avc1][ext=mp4]+ba[ext=m4a]/"
    "bv*[height<=1080]+ba[ext=m4a]/best[ext=mp4][height<=1080]/best"
)
# 抖音: 音视频一体 mp4, 优先 h264 1080p
FORMAT_DOUYIN = "bv*[vcodec^=h264][height>=1080]/bv*[vcodec^=h264]/bv*/best"

TASK_TIMEOUT = int(os.environ.get("DOWNLOAD_TIMEOUT", "3600"))


# ---------------- 工具函数 ----------------
def clean_url(url):
    """去掉社交平台分享链接的追踪参数, 降低触发登录墙/限流的概率。"""
    try:
        p = urllib.parse.urlparse(url)
        host = (p.hostname or "").lower()
        strip_hosts = ("instagram.com", "twitter.com", "x.com", "tiktok.com")
        if any(host == h or host.endswith("." + h) for h in strip_hosts):
            if p.query or p.fragment:
                return urllib.parse.urlunparse(p._replace(query="", fragment=""))
    except Exception:
        pass
    return url


def is_douyin(url):
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    return host == "douyin.com" or host.endswith(".douyin.com")


def sanitize(name, strip_hashtags=False):
    """清理文件名: 去掉网盘/Windows 处理不了的特殊标点。"""
    if strip_hashtags and "#" in name:
        name = name.split("#", 1)[0].strip()
    name = name.replace("#", " ").replace("\uFF5C", " ")
    name = re.sub(r"[\u203c\u2047-\u2049\u2753-\u2755\u2757][\ufe0e\ufe0f]?", " ", name)
    for ch in '？?“”"‘’\'`《》「」『』！!。：:；;，,()（）[]【】{}':
        name = name.replace(ch, " ")
    name = re.sub(r'[<>:"/\\|*\x00-\x1f]', "", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name[:120] or "video"


def friendly_error(e):
    """把技术报错翻译成人话。"""
    msg = str(e)
    low = msg.lower()
    if ("rate-limit" in low or "login page" in low
            or "authentication is required" in low or "cookies" in low):
        return "该平台触发了登录限制, 匿名访问被拒 (需要登录 Cookie)"
    if ("can't find any video" in low or "unsupported url" in low
            or "no video formats" in low):
        return "这个链接或平台暂不支持下载"
    if "drm" in low or "widevine" in low:
        return "该视频有 DRM 加密保护, 无法下载"
    if ("connectionreset" in low or "10054" in low or "connection aborted" in low
            or "giving up after" in low or "timed out" in low or "socket" in low
            or "getaddrinfo failed" in low or "502" in low):
        return "网络中断导致下载失败, 稍后重新发一次链接即可"
    if "403" in low and "youtube" in low:
        return "YouTube 挑战验证失败, 请确认 Node.js 已安装后重试"
    return "处理失败: " + html.escape(msg[:120])


def get_ffmpeg():
    """优先用 imageio-ffmpeg 自带的二进制, 其次系统 PATH 里的 ffmpeg。"""
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass
    return shutil.which("ffmpeg")


def check_ytdlp():
    """检查 yt-dlp 是否可用。"""
    env = os.environ.copy()
    try:
        r = subprocess.run([PY, "-m", "yt_dlp", "--version"],
                           capture_output=True, text=True, timeout=30, env=env)
        if r.returncode == 0:
            return r.stdout.strip()
    except Exception:
        pass
    return None


def yt_base_cmd(url):
    """返回 (命令前缀, 额外环境变量)。抖音走补丁版(如已装), 其余走原版。"""
    if is_douyin(url) and DOUYIN_PATCH_DIR and os.path.isdir(DOUYIN_PATCH_DIR):
        env = {"PYTHONPATH": DOUYIN_PATCH_DIR}
        return [PY, "-m", "yt_dlp", "--no-playlist"], env
    # 其余站点: 原版 + EJS 挑战求解 + 网络健壮参数
    return [
        PY, "-m", "yt_dlp", "--no-playlist",
        "--js-runtimes", "node", "--remote-components", "ejs:github",
        "--retries", "15", "--fragment-retries", "15",
        "--retry-sleep", "2", "--concurrent-fragments", "2",
        "--socket-timeout", "30",
    ], {}


def run_yt(cmd_parts, url, env_extra):
    env = os.environ.copy()
    env["NODE_OPTIONS"] = (env.get("NODE_OPTIONS", "") + " --allow-fs-read=*").strip()
    env.update(env_extra)
    no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(
        cmd_parts + [url], capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=TASK_TIMEOUT,
        env=env, creationflags=no_window,
    )


def read_video_info(work, stem):
    """Read metadata saved by the download."""
    for path in glob.glob(os.path.join(work, stem + "*.info.json")):
        try:
            with open(path, encoding="utf-8") as handle:
                info = json.load(handle)
            if isinstance(info, dict) and info:
                return info
        except (OSError, ValueError):
            continue
    return {}


def get_title(url):
    """兜底: 单独取标题。"""
    prefix, env_extra = yt_base_cmd(url)
    r = run_yt(prefix + ["--dump-single-json", "--skip-download"], url, env_extra)
    try:
        return json.loads(r.stdout).get("title", "")
    except Exception:
        return ""


def download(url, out_dir, quality):
    url = clean_url(url)
    douyin = is_douyin(url)
    os.makedirs(out_dir, exist_ok=True)
    work = os.path.join(out_dir, "_tmp_%d" % int(time.time() * 1000))
    os.makedirs(work, exist_ok=True)
    try:
        stem = "video"
        out_tpl = os.path.join(work, stem + ".%(ext)s")
        prefix, env_extra = yt_base_cmd(url)
        dl = prefix + ["--write-info-json", "-o", out_tpl]
        if douyin:
            dl += ["-f", FORMAT_DOUYIN, "--merge-output-format", "mp4"]
        else:
            fmt = FORMAT_1080 if quality == "1080" else (
                FORMAT_720 if quality == "720" else "best")
            dl += ["-f", fmt, "--merge-output-format", "mp4"]
            ffmpeg = get_ffmpeg()
            if ffmpeg:
                dl += ["--ffmpeg-location", ffmpeg]

        r = run_yt(dl, url, env_extra)
        if r.returncode != 0:
            raise RuntimeError("下载失败: %s" % (r.stderr or r.stdout)[-500:])

        files = [f for f in glob.glob(os.path.join(work, "*.mp4"))
                 if not re.search(r"\.f\d+\.", os.path.basename(f))]
        if not files:
            raise RuntimeError("未找到合并后的 MP4 文件")
        local_file = files[0]

        info = read_video_info(work, stem) or {"title": get_title(url)}
        clean_title = video_name(info, url, sanitize, strip_hashtags=douyin)
        final = os.path.join(out_dir, clean_title + ".mp4")
        shutil.move(local_file, final)
        size_mb = os.path.getsize(final) / 1024 / 1024
        return {"ok": True, "file": final, "size_mb": round(size_mb, 1),
                "title": clean_title}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description="国内外主流视频网站下载神器")
    ap.add_argument("url", help="视频分享链接")
    ap.add_argument("--out", default="./downloads", help="保存目录 (默认 ./downloads)")
    ap.add_argument("--quality", default="720", choices=["720", "1080", "best"],
                    help="清晰度 (默认 720; 抖音固定直出 1080p)")
    args = ap.parse_args()

    if not check_ytdlp():
        print(json.dumps({"ok": False, "error": "缺少 yt-dlp, 请先按 setup.md 安装依赖"},
                         ensure_ascii=False))
        sys.exit(1)

    try:
        result = download(args.url, args.out, args.quality)
        print(json.dumps(result, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"ok": False, "error": friendly_error(e)}, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main()
