# 视频下载机器人

发一个视频链接给 Telegram Bot，本机自动下载、上传到 Google Drive，并通知你和企业微信群。

## 流程

```
Telegram 发链接
   ↓
本机长轮询收到消息（校验用户 ID）
   ↓
yt-dlp 下载（720p H.264 + 中文原声）
   ↓
文件名去掉问号等非法字符
   ↓
rclone 上传 Google Drive「视频下载」文件夹 + 大小校验
   ↓
Telegram 私聊通知 + 企业微信群机器人通知
```

## 依赖

- Python 3.13+
- `pip install -r requirements.txt`
- [yt-dlp](https://github.com/yt-dlp/yt-dlp)、imageio-ffmpeg（提供 ffmpeg）
- [rclone](https://rclone.org/)（需先配置好名为 `gdrive` 的 remote）

## 配置

1. 复制 `.env.example` 为 `.env`
2. 填入：
   - `TELEGRAM_TOKEN`：Bot Token（找 @BotFather 申请）
   - `ALLOWED_CHAT_IDS`：允许使用的用户 ID（发给 bot `/start` 后可从日志或 `getUpdates` 获取）
   - `WECOM_WEBHOOK`：企业微信群机器人 Webhook 地址
3. 按需修改 `config.py` 中的工具路径、目标文件夹、格式策略

`.env` 含敏感凭据，已被 `.gitignore` 排除，不会上传。

## 运行

```bash
python bot.py
```

日志输出到 `logs/bot_YYYYMMDD.log`。

## 开机自启（Windows）

把 `启动机器人.vbs` 的副本放进启动文件夹：

```
%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup
```

它用 `pythonw` 静默运行，不弹窗口。注意按你的实际路径修改 VBS 里的 Python 和脚本路径。

## 支持的网站

yt-dlp 支持 1700+ 站点，包括 YouTube、B站、抖音、Twitter/X、Instagram、TikTok 等。DRM 加密的付费流媒体（Netflix 等）不支持。

## 注意

- 默认下载 720p H.264 + 中文音轨，格式策略见 `config.py` 的 `VIDEO_FORMAT`
- 文件名中的 `?`/`？` 会被去掉（rclone 在 Windows 下会把它当通配符导致上传失败）
- 任务串行处理，避免并发冲突
