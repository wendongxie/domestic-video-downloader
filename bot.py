# -*- coding: utf-8 -*-
"""
视频下载机器人
Telegram 收链接 -> yt-dlp 下载 -> rclone 上传 Google Drive -> Telegram + 企业微信双通知
"""
import os
import re
import sys
import html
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

from skill.scripts.video_naming import video_name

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
def clean_url(url):
    """清洗分享链接：去掉社交平台的追踪参数，降低触发登录墙/限流的概率。

    IG 实测：带 ?cnvx= / ?hvrq= 的分享链接会被跳转到登录页并触发匿名限流，
    去掉 query 用干净链接即可正常匿名访问。此清洗对 YouTube/抖音等无害：
    - 只针对已知平台剥离整段 query；
    - 其他平台原样返回（避免误伤时间戳、播放列表等有效参数）。
    """
    try:
        p = urllib.parse.urlparse(url)
        host = (p.hostname or "").lower()
        # 这些平台的分享链接 query 全是追踪参数，路径本身已能唯一定位视频
        strip_hosts = ("instagram.com", "twitter.com", "x.com", "tiktok.com")
        if any(host == h or host.endswith("." + h) for h in strip_hosts):
            if p.query or p.fragment:
                return urllib.parse.urlunparse(p._replace(query="", fragment=""))
    except Exception:
        pass
    return url


def is_instagram(url):
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    return host == "instagram.com" or host.endswith(".instagram.com")


def sanitize(name, strip_hashtags=False):
    """清理文件名：去掉 rclone/Windows 处理不了的特殊标点"""
    # 抖音标题常带一长串 #话题标签，截掉让文件名简洁
    if strip_hashtags and "#" in name:
        name = name.split("#", 1)[0].strip()
    name = name.replace("#", " ").replace("\uFF5C", " ")
    name = re.sub(r"[\u203c\u2047-\u2049\u2753-\u2755\u2757][\ufe0e\ufe0f]?", " ", name)
    # 问号类（rclone 当通配符）、引号类（命令行解析错乱）、中文标点
    for ch in '？?“”"‘’\'`《》「」『』！!。：:；;，,。()（）[]【】{}':
        name = name.replace(ch, " ")
    name = re.sub(r'[<>:"/\\|*\x00-\x1f]', "", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name[:120] or "video"


def friendly_error(e):
    """把技术报错翻译成人话，让用户一眼看懂失败原因。详细堆栈仍写日志。"""
    msg = str(e)
    low = msg.lower()
    if msg.startswith("上传已终止："):
        return html.escape(msg)
    if "rate-limit" in low or "login page" in low or "authentication is required" in low or "cookies" in low:
        return "该平台触发了登录限制，匿名访问被拒，暂时下不了（需要登录 Cookie）"
    if "can't find any video" in low or "unsupported url" in low or "no video formats" in low:
        return "这个链接或平台暂不支持下载"
    if "drm" in low or "widevine" in low:
        return "该视频有 DRM 加密保护，无法下载"
    if ("connectionreset" in low or "10054" in low or "connection aborted" in low
            or "giving up after" in low or "timed out" in low or "socket" in low):
        return "网络中断导致下载失败，稍后重新发一次链接即可"
    if "上传失败" in msg or "校验失败" in msg or "directory not found" in low:
        return "上传到网盘时出错，稍后重新发一次链接即可"
    return "处理失败：" + html.escape(msg[:120])


def tg_send(chat_id, text, reply_to=None):
    """发送一条消息，成功返回 message_id（供后续编辑），失败返回 None。"""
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
        data = r.json() if r.status_code == 200 else {}
        if not data.get("ok"):
            log.warning("Telegram 发送失败: %s %s", r.status_code, r.text[:200])
            return None
        return (data.get("result") or {}).get("message_id")
    except Exception as e:
        log.warning("Telegram 发送异常: %s", e)
        return None


def tg_edit(chat_id, message_id, text):
    """编辑已发出的消息（用于进度更新，避免刷屏）。成功返回 True。"""
    payload = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    try:
        r = requests.post(TG_API + "editMessageText", json=payload, timeout=20)
        data = r.json() if r.status_code == 200 else {}
        if data.get("ok"):
            return True
        desc = str(data.get("description", ""))
        if "not modified" in desc.lower():
            # 内容没变化（百分比相同），视为已更新，不要再发新消息
            return True
        log.warning("Telegram 编辑失败: %s %s", r.status_code, r.text[:200])
    except Exception as e:
        log.warning("Telegram 编辑异常: %s", e)
    return False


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
    # 网络健壮性：偶发 10054 连接重置时退避重试，降低分片并发避免被远端掐断
    return [
        sys.executable, "-m", "yt_dlp", "--no-playlist", "--js-runtimes", "node",
        "--remote-components", "ejs:github",
        "--retries", "15", "--fragment-retries", "15",
        "--retry-sleep", "2", "--concurrent-fragments", "2",
        "--socket-timeout", "30",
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


def parse_progress(kind, line):
    """从 yt-dlp / rclone 的输出行里解析百分比，解析不到返回 None。"""
    if not line:
        return None
    if kind == "ytdlp":
        m = re.search(r"\[download\][^%]{0,40}?(\d{1,3}(?:\.\d+)?)%\s+of", line)
        if not m:
            m = re.search(r"\[download\]\s+(\d{1,3}(?:\.\d+)?)%", line)
        return float(m.group(1)) if m else None
    if kind == "rclone":
        # rclone --progress 在管道(非TTY)下混着输出两类 Transferred 行：
        #   A 字节进度: "Transferred:  \t  45 MiB / 211 MiB, 21%, 2 MiB/s, ETA 1m"
        #   B 文件计数: "Transferred:  0 / 1, 0%"  (传完整个文件前一直是 0%)
        # 必须只认 A（带 B/KiB/MiB/GiB/TiB 字节单位），否则 B 的 0% 会把
        # 真实进度反复覆盖回 0%，表现为上传进度一直停在 0%。
        byte_pct = re.findall(
            r"Transferred:\s+[\d.]+\s*(?:KiB|MiB|GiB|TiB|B)\s*/\s*"
            r"[\d.]+\s*(?:KiB|MiB|GiB|TiB|B)[^\r\n]*?,\s*(\d{1,3}(?:\.\d+)?)%",
            line,
        )
        if byte_pct:
            # 一个输出块可能粘了多条，取最后一条（最新）
            return float(byte_pct[-1])
        # 兜底极简格式 "Transferred: 45% / 100%"
        m = re.search(r"Transferred:\s*(\d{1,3})%\s*/", line)
        return float(m.group(1)) if m else None
    return None


def _progress_reader(stream, sink, state, kind):
    """后台流式读取子进程输出；kind 非空时把最新百分比写入 state。"""
    buf = ""
    try:
        # 关键：不能用 read(4096)——进度文本很短，凑不满 4096 字节会一直
        # 阻塞到进程结束，导致 wait 循环没机会推送。用 read(1) 逐字符读，
        # 进度文本总量很小（十几分钟也就几 KB），性能可接受。
        while True:
            ch = stream.read(1)
            if not ch:
                break
            sink.append(ch)
            if kind:
                if ch in "\r\n":
                    if buf.strip():
                        pct = parse_progress(kind, buf)
                        if pct is not None:
                            state["pct"] = pct
                    buf = ""
                else:
                    buf += ch
                    if len(buf) > 512:
                        buf = buf[-256:]
        if kind and buf.strip():
            pct = parse_progress(kind, buf)
            if pct is not None:
                state["pct"] = pct
    finally:
        try:
            stream.close()
        except Exception:
            pass


def run_stream(cmd, timeout, env, kind, status_cb, label):
    """流式执行子进程，实时解析进度并节流推送，返回 CompletedProcess。

    语义与 subprocess.run(capture_output=True, timeout=) 一致：
    完整收集 stdout/stderr、返回 returncode、超时抛 TimeoutExpired。
    进度推送做节流：距上次 >=3 秒更新一条（进度走编辑消息，不必怕刷屏）。
    """
    no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace",
        env=env, creationflags=no_window,
    )
    out_chunks, err_chunks = [], []
    state = {"pct": None, "last_t": 0.0, "last_pct": -1.0}
    # yt-dlp 把进度写到 stdout，rclone 写到 stderr；两个流都解析，互不干扰
    # （解析函数各自匹配自己的特征串，不匹配就返回 None）。
    threads = [
        threading.Thread(target=_progress_reader,
                         args=(proc.stdout, out_chunks, state, kind), daemon=True),
        threading.Thread(target=_progress_reader,
                         args=(proc.stderr, err_chunks, state, kind), daemon=True),
    ]
    for t in threads:
        t.start()
    start = time.monotonic()
    while True:
        try:
            # 每 1 秒检查一次进度，配合 >=3 秒节流，实际约 3 秒更新一条
            rc = proc.wait(timeout=1)
            break
        except subprocess.TimeoutExpired:
            if time.monotonic() - start >= timeout:
                proc.kill()
                proc.wait()
                for t in threads:
                    t.join(timeout=2)
                raise subprocess.TimeoutExpired(cmd, timeout)
            pct = state["pct"]
            if pct is not None:
                now = time.monotonic()
                dt = now - state["last_t"]
                if dt >= 3:
                    state["last_t"], state["last_pct"] = now, pct
                    try:
                        status_cb("%s %.0f%%" % (label, pct))
                    except Exception as exc:
                        log.warning("进度推送失败: %s", exc)
    for t in threads:
        t.join(timeout=5)
    return subprocess.CompletedProcess(cmd, rc, "".join(out_chunks), "".join(err_chunks))


def get_title(url):
    """兜底：单独取标题（兼容 write-info-json 没产出 metadata 的站点）。"""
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


def download_and_upload(url, chat_id, msg_id, status_cb):
    """完整流程：单次请求下载 -> 读元数据改名 -> 上传 -> 返回 (文件名, 大小)"""
    url = clean_url(url)
    douyin = is_douyin(url)
    work = os.path.join(config.DOWNLOAD_DIR, "task_%d" % int(time.time() * 1000))
    os.makedirs(work, exist_ok=True)
    keep_download = False
    try:
        # 用固定临时名下载，--write-info-json 顺带产出元数据：
        # 把原先「取标题(请求1) + 下载(请求2)」合并为单次 yt-dlp 请求，
        # 显著降低 IG 等站点匿名滑动限流的触发概率。
        stem = "video"
        out_tpl = os.path.join(work, stem + ".%(ext)s")
        status_cb("正在下载视频…")
        prefix, env_extra = yt_base_cmd(url)
        dl_parts = prefix + ["--write-info-json", "-o", out_tpl, "--progress"]
        if douyin:
            dl_parts += ["-f", config.DOUYIN_FORMAT, "--merge-output-format", "mp4"]
            status_cb("正在下载视频（抖音 1080p）…")
        else:
            dl_parts += ["-f", config.VIDEO_FORMAT, "--merge-output-format", "mp4"]
            ffmpeg = get_ffmpeg()
            if ffmpeg:
                dl_parts += ["--ffmpeg-location", ffmpeg]
            status_cb("正在下载视频（720p + 中文原声）…")
        # 下载阶段流式执行，实时解析 yt-dlp 进度并节流推送到 Telegram
        dl_env = os.environ.copy()
        dl_env["NODE_OPTIONS"] = (dl_env.get("NODE_OPTIONS", "") + " --allow-fs-read=*").strip()
        dl_env.update(env_extra)
        r = run_stream(dl_parts + [url], config.TASK_TIMEOUT, dl_env,
                       "ytdlp", status_cb, "下载进度")

        if r.returncode != 0:
            raise RuntimeError("下载失败: %s" % (r.stderr or r.stdout)[-500:])

        files = [f for f in glob.glob(os.path.join(work, "*.mp4"))
                 if not re.search(r"\.f\d+\.", os.path.basename(f))]
        if not files:
            raise RuntimeError("未找到合并后的 MP4 文件")
        local_file = files[0]

        info = read_video_info(work, stem)
        if not info:
            status_cb("正在读取视频信息…")
            try:
                info = {"title": get_title(url)}
            except RuntimeError:
                log.warning("无法获取标题，使用来源和链接标识命名")
        clean_title = video_name(info, url, sanitize, strip_hashtags=douyin)
        log.info("标题: %s -> %s", info.get("title", ""), clean_title)

        # 重命名为干净标题后再上传
        final_name = clean_title + ".mp4"
        final_path = os.path.join(work, final_name)
        if os.path.abspath(local_file) != os.path.abspath(final_path):
            os.replace(local_file, final_path)
        local_file = final_path
        size_mb = os.path.getsize(local_file) / 1024 / 1024
        log.info("下载完成: %s (%.1f MB)", os.path.basename(local_file), size_mb)

        status_cb("正在上传到 Google Drive…")
        remote = "gdrive:%s/%s" % (config.GDRIVE_FOLDER, os.path.basename(local_file))
        upload_timeout = 15 * 60
        local_bytes = os.path.getsize(local_file)
        upload_budget = local_bytes + max(8 * 1024 * 1024, local_bytes // 10)
        try:
            up = run_stream(
                [config.RCLONE_EXE, "copyto", local_file, remote,
                 "--retries", "1", "--low-level-retries", "1",
                 "--contimeout", "15s", "--timeout", "60s",
                 "--max-transfer", f"{upload_budget}B", "--cutoff-mode", "HARD",
                 "--progress"],
                upload_timeout, os.environ.copy(), "rclone", status_cb, "上传进度",
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("上传已终止：超过 15 分钟，后续任务将继续处理") from exc
        if up.returncode == 8:
            raise RuntimeError("上传已终止：达到本任务的传输流量上限")
        if up.returncode != 0:
            error = "\n".join((up.stderr or "", up.stdout or ""))
            log.warning("rclone 上传失败，退出码 %s：%s", up.returncode, error.strip()[-500:])
            if drive_rate_limited(error):
                keep_download = True
                log.info("Google Drive 限流，保留本地文件：%s", local_file)
                raise RuntimeError("上传已终止：Google Drive API 限流，已保留本地视频，未自动重传")
            raise RuntimeError("上传已终止：Google Drive 上传失败，未自动重传")

        # 校验云端文件大小
        chk = run_cmd(
            [config.RCLONE_EXE, "ls", remote,
             "--retries", "1", "--low-level-retries", "1"], 120,
        )
        if chk.returncode != 0 and drive_rate_limited(chk.stderr or ""):
            keep_download = True
            log.info("Google Drive 校验限流，保留本地文件：%s", local_file)
            raise RuntimeError("上传已终止：Google Drive API 限流，暂未核验云端文件，已保留本地视频")
        if chk.returncode != 0 or not chk.stdout.strip():
            raise RuntimeError("上传后校验失败: 云端未找到文件")
        remote_size = int(chk.stdout.split()[0])
        if abs(remote_size - os.path.getsize(local_file)) > 1024:
            raise RuntimeError("上传后校验失败: 文件大小不一致")

        return os.path.basename(local_file), size_mb
    finally:
        if not keep_download:
            shutil.rmtree(work, ignore_errors=True)


def drive_rate_limited(error):
    return bool(re.search(
        r"rate_?limit_?exceeded|too many requests|\b429\b", error, re.IGNORECASE
    ))


def process_task(url, chat_id, msg_id):
    # 进度消息：每个阶段只发一条，后续用 editMessageText 更新同一条，避免刷屏
    progress_msg = {}

    def status(text):
        log.info("[chat %s] %s", chat_id, text)
        m = re.match(r"^(下载进度|上传进度)\s", text)
        if m:
            stage = m.group(1)
            mid = progress_msg.get(stage)
            if mid and tg_edit(chat_id, mid, text):
                return
            # 首次或编辑失败：发一条新的并记住它的 message_id
            new_mid = tg_send(chat_id, text, msg_id)
            if new_mid is not None:
                progress_msg[stage] = new_mid
            return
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
        tg_send(chat_id, "❌ " + friendly_error(e), msg_id)


def clean_expired_downloads(backup_dir):
    cutoff = time.time() - 24 * 60 * 60
    if not os.path.isdir(config.DOWNLOAD_DIR):
        return
    for task in os.scandir(config.DOWNLOAD_DIR):
        if not re.fullmatch(r"task_\d+", task.name):
            continue
        try:
            if (not task.is_dir(follow_symlinks=False) or
                    getattr(task.stat(follow_symlinks=False), "st_file_attributes", 0) & 0x400):
                continue
            with os.scandir(task.path) as entries:
                items = list(entries)
            if (task.stat().st_mtime > cutoff or any(
                not item.is_file(follow_symlinks=False) or
                getattr(item.stat(follow_symlinks=False), "st_file_attributes", 0) & 0x400 or
                item.stat(follow_symlinks=False).st_mtime > cutoff for item in items
            )):
                continue
            for item in items:
                os.unlink(item.path)
            os.rmdir(task.path)
            log.info("已清理超过 24 小时的下载目录：%s", task.name)
        except OSError as exc:
            log.warning("下载清理失败：%s", exc)

    if not backup_dir or not os.path.isdir(backup_dir):
        return
    for item in os.scandir(backup_dir):
        try:
            if (item.name.lower().endswith(".mp4") and
                    item.is_file(follow_symlinks=False) and
                    not (getattr(item.stat(follow_symlinks=False), "st_file_attributes", 0) & 0x400) and
                    item.stat(follow_symlinks=False).st_mtime <= cutoff):
                os.unlink(item.path)
                log.info("已清理超过 24 小时的视频副本：%s", item.name)
        except OSError as exc:
            log.warning("视频副本清理失败：%s", exc)


def worker():
    backup_dir = os.environ.get("VIDEO_BOT_BACKUP_CLEANUP_DIR")
    next_cleanup = 0
    while True:
        if time.monotonic() >= next_cleanup:
            try:
                clean_expired_downloads(backup_dir)
            except OSError as exc:
                log.warning("定时清理失败：%s", exc)
            next_cleanup = time.monotonic() + 15 * 60
        try:
            url, chat_id, msg_id = task_queue.get(timeout=max(0, next_cleanup - time.monotonic()))
        except queue.Empty:
            continue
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
        cleaned = clean_url(url)
        if cleaned != url:
            log.info("URL 清洗: %s -> %s", url, cleaned)
        url = cleaned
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
