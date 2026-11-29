# 视频下载机器人 · 操作手册

> 版本：1.0 ｜ 最后更新：2026-11-29
> 适用账号：Google Drive `bjmadongxi@gmail.com`
> 仓库：https://github.com/wendongxie/domestic-video-downloader（Public，项目名「国内外主流视频网站下载神器」）

---

## 一、它是干什么的

你在 Telegram 给机器人发一个视频链接，本机的程序会自动完成：

```
发链接 → 下载（720p 中文原声）→ 去掉文件名问号 → 上传 Google Drive
      → Telegram 回你成功通知 → 企业微信群也发一条成功提醒
```

不需要你开电脑前的任何软件，也不需要手动操作——服务常驻后台，开机自动启动。

---

## 二、日常使用（你只需要做这一件事）

1. 打开 Telegram，找到机器人（用户名见下方"凭据登记"）
2. 私聊发送视频链接，可以是 `youtube.com`、`youtu.be`、B站、抖音、Twitter/X、Instagram、TikTok 等 1700+ 站点
3. 稍等（几分钟，取决于视频大小），会收到两条通知：
   - **Telegram 私聊**：下载/上传结果
   - **企业微信群**：同样的成功提醒

机器人只会响应登记在册的用户 ID，其他人发的指令会被忽略。

### 支持的状态提示

发送链接后，机器人会依次回复：
- `✅ 收到，开始处理…`
- `正在读取视频信息…`
- `正在下载视频（720p + 中文原声）…`
- `正在上传到 Google Drive…`
- `✅ 下载并上传成功` / `❌ 处理失败：原因`

---

## 三、凭据登记

> 本节内容涉及敏感凭据，**公开仓库中仅保留占位符**。
> 真实凭据存放在本机 `.env` 文件（已被 `.gitignore` 排除，不会上传），
> 并另有一份完整留档通过邮件发送至 `bjmadongxi@gmail.com`。

| 项目 | 值 | 说明 |
|------|-----|------|
| Telegram Bot 用户名 | `<见 .env>` | 找 @BotFather 申请 |
| Telegram Bot Token | `<见 .env TELEGRAM_TOKEN>` | 机器人的 API 凭证 |
| 允许的用户 ID | `<见 .env ALLOWED_CHAT_IDS>` | 只有这些 ID 能下发任务 |
| 企业微信 Webhook | `<见 .env WECOM_WEBHOOK>` | 群机器人地址 |
| Google Drive 账号 | `bjmadongxi@gmail.com` | rclone remote 名 `gdrive` |
| 上传目录 | `视频下载` | Drive 根目录下的文件夹 |

**如需查看真实值**：在本机打开 `video_bot/.env`。

---

## 四、系统结构

| 文件 | 作用 |
|------|------|
| `bot.py` | 主程序：Telegram 轮询、任务队列、下载上传、通知 |
| `config.py` | 配置读取（从 `.env` 加载凭据，不含明文） |
| `.env` | 本机真实凭据（**不入库**） |
| `.env.example` | 凭据模板（入库） |
| `启动机器人.vbs` | 开机自启启动器（pythonw 静默运行） |
| `logs/` | 每日运行日志 |
| `downloads/` | 临时下载目录，任务完成后自动清理 |
| `offset.txt` | Telegram 消息偏移量，防止重启后重复处理 |

**工具链**：
- Python 3.13（路径：`C:\Users\Admin\.workbuddy\binaries\python\versions\3.13.12\python.exe`）
- yt-dlp（下载）+ imageio-ffmpeg（音视频合并）
- rclone v1.76.0（上传 Google Drive，配置在 `%APPDATA%\rclone\rclone.conf`）

---

## 五、日常维护

### 查看是否在运行

打开任务管理器 → 详细信息，找 `python.exe`，命令行应包含 `video_bot\bot.py`。

或看日志文件 `logs\bot_YYYYMMDD.log` 的最后几行，正常会显示轮询信息。

### 重启服务

1. 任务管理器结束掉运行 `bot.py` 的 Python 进程
2. 双击 `启动机器人.vbs`（或命令行 `python bot.py`）

### 修改配置后

改完 `.env` 或 `config.py` **必须重启服务**才生效。

### 查看日志

```
video_bot\logs\bot_YYYYMMDD.log
```

里面记录了每条任务的时间、标题、下载和上传结果、错误信息。

---

## 六、故障排查

| 现象 | 可能原因 | 处理 |
|------|----------|------|
| 发链接没反应 | 服务没运行 / 用户 ID 不在白名单 | 检查进程和 `.env` 里的 `ALLOWED_CHAT_IDS` |
| 提示"无法获取视频标题" | 视频被删除或区域限制 | 换链接确认；看日志详情 |
| 上传失败 | rclone 凭据过期 / 网络问题 | 命令行跑 `rclone lsd gdrive:` 测试；必要时重新授权 |
| 文件名带问号导致上传失败 | 标题里有 `？` | 已自动处理；若仍失败检查 `sanitize()` 函数 |
|  Telegram 收不到通知 | token 失效 / 网络问题 | 找 @BotFather 检查 token；看日志 |
| 企业微信群没提醒 | webhook 被重置 | 在群设置里重新生成机器人 webhook，更新 `.env` |

### 手动测试上传

```bash
rclone lsd gdrive:
rclone ls "gdrive:视频下载"
```

---

## 七、安全须知

1. **`.env` 绝不外传**——里面有 bot token 和群机器人地址，泄露后别人可以冒充你的 bot 发消息
2. 仓库已设为 **Public**，代码里同样不会出现任何明文凭据；公开的是代码与文档，`.env` 永远只留在本机
3. 如果凭据意外泄露：
   - Telegram：找 @BotFather 用 `/revoke` 重置 token
   - 企业微信：在群设置里删除并重建机器人，获得新 webhook
   - 更新 `.env` 并重启服务
4. 文件名中的问号 `?`/`？` 会被自动去除（rclone 在 Windows 下会把它当通配符，导致上传失败）

---

## 八、开机自启说明

启动文件夹位置：

```
%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup
```

里面放了 `VideoDownloadBot.vbs`，登录 Windows 后自动用 `pythonw` 静默启动机器人，不弹任何窗口。

如果要取消自启，删除该启动项即可。

---

## 九、常见问答

**Q：能下哪些网站？**
A：yt-dlp 支持的 1700+ 站点，包括 YouTube、B站、抖音、Twitter/X、Instagram、TikTok、Twitch、Vimeo 等。DRM 加密的付费流媒体（Netflix、Disney+）不支持。

**Q：默认下载什么画质？**
A：720p H.264 视频 + 中文原声 m4a 音轨，合并成 MP4。格式策略在 `config.py` 的 `VIDEO_FORMAT`，可自行修改（如改成 1080p）。

**Q：能同时发多个链接吗？**
A：能，任务会排队串行处理，避免冲突。

**Q：视频存在哪里？**
A：Google Drive 账号 `bjmadongxi@gmail.com` 根目录的「视频下载」文件夹。本机只保留临时文件，任务完成后自动清理。
