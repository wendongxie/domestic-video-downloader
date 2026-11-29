# -*- coding: utf-8 -*-
"""机器人配置文件（敏感凭据从 .env 读取，不入库）"""
import os
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

# Telegram Bot（从环境变量读取）
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "")

# 允许的 Telegram 用户 ID（留空表示不限制）
# 已锁定为本人账号，其他人发链接会被拒绝
ALLOWED_CHAT_IDS_STR = os.getenv("ALLOWED_CHAT_IDS", "8398457675")
ALLOWED_CHAT_IDS = [
    int(x) for x in ALLOWED_CHAT_IDS_STR.split(",") if x.strip().isdigit()
]

# 企业微信群机器人 Webhook（从环境变量读取）
WECOM_WEBHOOK = os.getenv("WECOM_WEBHOOK", "")

# 工具路径（按你的本机环境填写）
RCLONE_EXE = os.getenv(
    "RCLONE_EXE",
    r"E:\WorkBuddy\2026-11-29-13-53-00\rclone-v1.76.0-windows-amd64\rclone.exe",
)
GDRIVE_FOLDER = os.getenv("GDRIVE_FOLDER", "视频下载")

# 工作目录（临时下载、日志）
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DOWNLOAD_DIR = os.path.join(BASE_DIR, "downloads")
LOG_DIR = os.path.join(BASE_DIR, "logs")

# yt-dlp 格式策略：720p H.264 + 中文 m4a 原声，逐级回退
VIDEO_FORMAT = (
    "bv*[height<=720][vcodec^=avc1][ext=mp4]+ba[ext=m4a][language*=zh]/"
    "bv*[height<=720][vcodec^=avc1][ext=mp4]+ba[ext=m4a]/"
    "bv*[height<=720]+ba[ext=m4a]/"
    "best[ext=mp4][height<=720]/best"
)

# 单链接处理超时（秒）
TASK_TIMEOUT = 3600
