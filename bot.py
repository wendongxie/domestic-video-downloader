# -*- coding: utf-8 -*-
"""
视频下载机器人
Telegram 收链接 -> yt-dlp 下载 -> rclone 上传 Google Drive -> Telegram + 企业微信双通知
"""
import os
import re
import sys
import time
import json
import glob
import queue
import shutil
import logging
import datetime
import threading
import subprocess
import traceback
import urllib.parse

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config

# ---------- 日志 ----------
os.makedirs(config.LOG_DIR, exist_ok=True)
os.makedirs(config.DOWNLOAD_DIR, exist_ok=True)
log_file = os.path.join(
    config.LOG_DIR, "bot_%s.log" % datetime.date.today().strftime("%Y%m%d")
)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(log_file, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger("video_bot")

TG_API = "https://api.telegram.org/bot%s/" % config.TELEGRAM_TOKEN
OFFSET_FILE = os.path.join(config.BASE_DIR, "offset.txt")
URL_RE = re.compile(r"https?://[^\s<>\"]+", re.I)
task_queue = queue.Queue()


# ---------- 工具函数 ----------
def sanitize(name, strip_hashtags=False):
    """清理文件名：去掉 rclone/Windows 处理不了的特殊标点"""
    # 抖音标题常带一长串 #话题标签，截掉让文件名简洁
    if strip_hashtags and "#" in name:
        name = name.split("#", 1)[0].strip()
    name = name.replace("#", " ")
    # 问号类（rclone 当通配符）、引号类（命令行解析错乱）、中文标点
    for ch in '？?“”"‘’\'`《》「」『』！!。：:；;，,。()（）[]【】{}':
        name = name.replace(ch, " ")
    name = re.sub(r'[<>:"/\\|*\x00-\x1f]', "", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name[:120] or "video"


def tg_send(chat_id, text, reply_to=None):
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_to:
        payload["reply_to_message_id"] = reply_to
    try:
        r = requests.post(TG_API + "sendMessage", json=payload, timeout=20)
        if r.status_code != 200 or not r.json().get("ok"):
            log.warning("Telegram 发送失败: %s %s", r.status_code, r.text[:200])
    except Exception as e:
        log.warning("Telegram 发送异常: %s", e)


def wecom_send(text):
    try:
        r = requests.post(
            config.WECOM_WEBHOOK,
            json={"msgtype": "text", "text": {"content": text}},
            timeout=20,
        )
        data = r.json()
        if data.get("errcode") != 0:
            log.warning("企业微信发送失败: %s", data)
        else:
            log.info("企业微信通知已发送")
    except Exception as e:
        log.warning("企业微信发送异常: %s", e)


def get_ffmpeg():
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def run_cmd(cmd, timeout):
    # node 22+ 默认限制文件系统读取，yt-dlp 的 EJS 挑战脚本需要放开，
    # 否则 YouTube 会返回 403。给子进程注入 NODE_OPTIONS。
    env = os.environ.copy()
    env["NODE_OPTIONS"] = (env.get("NODE_OPTIONS", "") + " --allow-fs-read=*").strip()
    # 隐藏子进程控制台窗口：bot 用 pythonw 静默运行，若不加这个标志，
    # 调用 rclone / yt-dlp 时 Windows 会弹出黑色的控制台窗口。
    no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=env,
        creationflags=no_window,
    )


def is_douyin(url):
    """判断是否为抖音链接（含短链 v.douyin.com）"""
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    return host == "douyin.com" or host.endswith(".douyin.com")


def yt_base_cmd(url):
    """返回 (命令前缀, 额外环境变量)。抖音走社区补丁版，其余走原版。"""
    if is_douyin(url):
        # 补丁版放在独立目录，用 PYTHONPATH 让它优先于已装的原版
        env = {}
        if os.path.isdir(config.DOUYIN_YTDLP_DIR):
            env["PYTHONPATH"] = config.DOUYIN_YTDLP_DIR
        return [sys.executable, "-m", "yt_dlp", "--no-playlist"], env
    # YouTube 等站点：原版 + EJS 挑战求解（解决 403）
    return [
        sys.executable, "-m", "yt_dlp", "--no-playlist", "--js-runtimes", "node",
        "--remote-components", "ejs:github",
    ], {}


def run_yt(cmd_parts, url, env_extra, timeout):
    """执行 yt-dlp 命令，合并额外环境变量。"""
    env = os.environ.copy()
    env["NODE_OPTIONS"] = (env.get("NODE_OPTIONS", "") + " --allow-fs-read=*").strip()
    env.update(env_extra)
    no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(
        cmd_parts + [url],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout, env=env, creationflags=no_window,
    )


def get_title(url):
    """先取标题，用于生成干净的文件名（用 JSON 输出，避免警告行干扰）"""
    prefix, env_extra = yt_base_cmd(url)
    r = run_yt(prefix + ["--dump-single-json", "--skip-download"], url, env_extra, 180)
    try:
        info = json.loads(r.stdout)
        title = info.get("title", "")
    except Exception:
        title = ""
    if not title:
        raise RuntimeError("无法获取视频标题: %s" % (r.stderr or r.stdout)[-300:])
    return title


def download_and_upload(url, chat_id, msg_id, status_cb):
    """完整流程：下载 -> 去问号 -> 上传 -> 返回 (文件名, 大小)"""
    work = os.path.join(config.DOWNLOAD_DIR, "task_%d" % int(time.time() * 1000))
    os.makedirs(work, exist_ok=True)
    try:
        status_cb("正在读取视频信息…")
        title = get_title(url)
        clean_title = sanitize(title, strip_hashtags=is_douyin(url))
        log.info("标题: %s -> %s", title, clean_title)

        out_tpl = os.path.join(work, clean_title + ".%(ext)s")
        douyin = is_douyin(url)
        if douyin:
            status_cb("正在下载视频（抖音 1080p）…")
            prefix, env_extra = yt_base_cmd(url)
            dl_parts = prefix + ["-f", config.DOUYIN_FORMAT,
                                 "--merge-output-format", "mp4", "-o", out_tpl]
            r = run_yt(dl_parts, url, env_extra, config.TASK_TIMEOUT)
        else:
            status_cb("正在下载视频（720p + 中文原声）…")
            ffmpeg = get_ffmpeg()
            prefix, env_extra = yt_base_cmd(url)
            dl_parts = prefix + ["-f", config.VIDEO_FORMAT,
                                 "--merge-output-format", "mp4", "-o", out_tpl]
            if ffmpeg:
                dl_parts += ["--ffmpeg-location", ffmpeg]
            r = run_yt(dl_parts, url, env_extra, config.TASK_TIMEOUT)

        if r.returncode != 0:
            raise RuntimeError("下载失败: %s" % (r.stderr or r.stdout)[-500:])

        files = [f for f in glob.glob(os.path.join(work, "*.mp4"))
                 if not re.search(r"\.f\d+\.", os.path.basename(f))]
        if not files:
            raise RuntimeError("未找到合并后的 MP4 文件")
        local_file = files[0]
        size_mb = os.path.getsize(local_file) / 1024 / 1024
        log.info("下载完成: %s (%.1f MB)", os.path.basename(local_file), size_mb)

        status_cb("正在上传到 Google Drive…")
        remote = "gdrive:%s/%s" % (config.GDRIVE_FOLDER, os.path.basename(local_file))
        up = run_cmd(
            [config.RCLONE_EXE, "copyto", local_file, remote],
            config.TASK_TIMEOUT,
        )
        if up.returncode != 0:
            raise RuntimeError("上传失败: %s" % (up.stderr or up.stdout)[-500:])

        # 校验云端文件大小
        chk = run_cmd([config.RCLONE_EXE, "ls", remote], 120)
        if chk.returncode != 0 or not chk.stdout.strip():
            raise RuntimeError("上传后校验失败: 云端未找到文件")
        remote_size = int(chk.stdout.split()[0])
        if abs(remote_size - os.path.getsize(local_file)) > 1024:
            raise RuntimeError("上传后校验失败: 文件大小不一致")

        return os.path.basename(local_file), size_mb
    finally:
        shutil.rmtree(work, ignore_errors=True)


def process_task(url, chat_id, msg_id):
    def status(text):
        log.info("[chat %s] %s", chat_id, text)
        tg_send(chat_id, text, msg_id)

    tg_send(chat_id, "✅ 收到，开始处理…", msg_id)
    try:
        filename, size_mb = download_and_upload(url, chat_id, msg_id, status)
        ok = (
            "✅ 下载并上传成功\n"
            "文件：%s\n"
            "大小：%.1f MB\n"
            "位置：Google Drive / %s" % (filename, size_mb, config.GDRIVE_FOLDER)
        )
        tg_send(chat_id, ok, msg_id)
        wecom_send("【视频下载成功】\n" + ok)
        log.info("任务成功: %s", filename)
    except Exception as e:
        log.error("任务失败: %s\n%s", e, traceback.format_exc())
        tg_send(chat_id, "❌ 处理失败：%s" % str(e)[:400], msg_id)


def worker():
    while True:
        url, chat_id, msg_id = task_queue.get()
        try:
            process_task(url, chat_id, msg_id)
        except Exception as e:
            log.error("worker 异常: %s", e)
        finally:
            task_queue.task_done()
            time.sleep(1)  # 简单限速，避免连续任务冲突


# ---------- Telegram 轮询 ----------
def load_offset():
    try:
        with open(OFFSET_FILE, "r", encoding="utf-8") as f:
            return int(f.read().strip())
    except Exception:
        return 0


def save_offset(offset):
    try:
        with open(OFFSET_FILE, "w", encoding="utf-8") as f:
            f.write(str(offset))
    except Exception as e:
        log.warning("保存 offset 失败: %s", e)


def handle_message(msg):
    chat_id = msg.get("chat", {}).get("id")
    text = msg.get("text", "") or msg.get("caption", "") or ""
    msg_id = msg.get("message_id")

    if config.ALLOWED_CHAT_IDS and chat_id not in config.ALLOWED_CHAT_IDS:
        log.warning("拒绝未授权 chat_id: %s", chat_id)
        return

    cmd = text.strip().split()[0].lower() if text.strip() else ""
    if cmd in ("/start", "/help"):
        tg_send(
            chat_id,
            "你好，把视频链接发给我即可。\n"
            "我会下载 720p 中文原声版本，上传到 Google Drive 的「%s」文件夹，"
            "完成后通知你和企业微信群。" % config.GDRIVE_FOLDER,
            msg_id,
        )
        return

    urls = URL_RE.findall(text)
    if not urls:
        tg_send(chat_id, "请发送视频链接（http/https 开头）", msg_id)
        return

    for url in urls:
        url = url.rstrip(".,;)）】")
        log.info("收到任务: %s (chat %s)", url, chat_id)
        task_queue.put((url, chat_id, msg_id))


def poll_loop():
    offset = load_offset()
    log.info("启动 Telegram 轮询，offset=%s", offset)
    while True:
        try:
            params = {"offset": offset, "timeout": 30, "allowed_updates": ["message"]}
            r = requests.get(TG_API + "getUpdates", params=params, timeout=40)
            data = r.json()
            if not data.get("ok"):
                log.warning("getUpdates 失败: %s", data)
                time.sleep(5)
                continue
            for upd in data.get("result", []):
                offset = max(offset, upd["update_id"] + 1)
                save_offset(offset)
                if "message" in upd:
                    try:
                        handle_message(upd["message"])
                    except Exception as e:
                        log.error("处理消息异常: %s", e)
        except requests.exceptions.RequestException as e:
            log.warning("网络异常，5 秒后重试: %s", e)
            time.sleep(5)
        except Exception as e:
            log.error("轮询异常: %s\n%s", e, traceback.format_exc())
            time.sleep(5)


if __name__ == "__main__":
    log.info("=" * 50)
    log.info("视频下载机器人启动")
    threading.Thread(target=worker, daemon=True).start()
    try:
        tg_send(list(config.ALLOWED_CHAT_IDS)[0] if config.ALLOWED_CHAT_IDS else "", "机器人已启动") if False else None
        poll_loop()
    except KeyboardInterrupt:
        log.info("程序退出")
