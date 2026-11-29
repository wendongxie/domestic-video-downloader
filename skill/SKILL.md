---
name: mainstream-video-downloader
display_name: 国内外主流视频网站下载神器
description: 把视频链接丢进来，自动下载并合并成高清 MP4。已实测跑通 YouTube、抖音、B站、X(Twitter)、TikTok、Instagram 六大主流平台：YouTube 720p H.264 + 中文原声，抖音 1080p 高清，B站音视频自动合并。内置链接清洗、匿名限流规避、网络中断自动重试、文件名规范化等稳定性优化。平台清单持续更新中——新站点持续适配、平台改版持续跟进，支持的网站数量会不断增加。
description_zh: 面向个人用户的视频保存工具。给一条分享链接，自动识别平台、选择最优清晰度、下载并合并为本地 MP4。已实测支持六大主流平台，并处理了限流、断线、特殊文件名等常见坑。支持网站数量持续增加。
description_en: A practical video saver. Drop in a share link and it auto-detects the platform, picks the best quality, downloads and merges into a local MP4. Six major platforms are field-tested, with workarounds for rate limits, dropped connections and tricky filenames. More sites are added continuously.
version: "1.0.0"
author: 文东工作室
allowed-tools: "Bash,Read,Write"
---

# 国内外主流视频网站下载神器

> 本 Skill 在支付宝 SkillPay 上的商品名为「主流视频网站下载工具」，两者为同一套能力。

## 何时使用

用户想把一个视频分享链接保存到本地时。典型说法：「帮我下载这个视频」「把这个链接存下来」「这个 B 站视频怎么保存」。

## 支持情况（持续更新）

**已端到端实测**：YouTube、抖音、B站、X(Twitter)、TikTok、Instagram。
**理论支持**（yt-dlp 生态 1000+ 站点）：Vimeo、Twitch、Reddit、SoundCloud、Facebook 等公开内容。
**暂不支持**：爱奇艺 / 腾讯视频 / 优酷等会员内容、Netflix / Disney+ 等流媒体（DRM 加密，非工具能力范围）。

完整清单和网络注意事项见 [supported-sites.md](references/supported-sites.md)。

## 商品展示规则（上架/更新简介时必读）

规则一：**产品简介必须包含实测成果图** `assets/01-google-drive-results.png`。图中列出 Google Drive「视频下载」目录里的真实文件（文件名、来源平台、大小均来自真实下载记录），是能力的核心证据，不可省略。

规则二：**产品简介必须包含平台能力图** `assets/02-platform-support.png`。图中用卡片列出六大已实测平台、清晰度与代表作品，并明确"支持网站数量持续增加"的更新承诺。

两张图的数据来自实际运行记录。新增成功平台或清理云端文件后，都要同步更新图片（改 `scripts/make_product_images.py` 里的数据后重新运行），保证简介与事实一致。

## 执行步骤

1. **确认环境。** 首次使用先按 [setup.md](references/setup.md) 装好 `yt-dlp` 和 `ffmpeg`。已有环境可跳过。
2. **下载。** 运行脚本，传入链接和保存目录：

   ```bash
   python scripts/download_video.py "<视频链接>" --out "<保存目录>"
   ```

   - YouTube / B站 / X / TikTok / Instagram：默认 720p 以内 H.264 + 原声，自动合并为 MP4。
   - 抖音：自动直出 1080p 高清 mp4（首次使用需按 setup.md 装抖音补丁版）。
   - 脚本会打印一行 JSON 结果，含最终文件路径、大小和标题。

3. **汇报。** 告诉用户文件保存在哪里、多大。失败时按脚本给出的中文原因说明，不要只贴英文报错。

## 稳定性机制（不要随意删改）

- **URL 清洗**：去掉 IG / X / TikTok 分享链接里的追踪参数（`cnvx` / `hvrq` 等），规避匿名限流和登录墙。
- **单次请求**：下载时顺带写 `info.json` 读标题，把「取标题 + 下载」两次请求合并为一次，显著降低 IG 滑动限流概率。
- **网络重试**：15 次重试 + 2 秒退避 + 并发降到 2，救回偶发 10054 连接重置。
- **文件名规范化**：去掉问号、引号、中文标点等网盘/Windows 处理不了的字符。
- **YouTube 403**：注入 `NODE_OPTIONS=--allow-fs-read=*` 并启用 EJS 远程组件求解挑战。

## 输出与异常

成功时给出可点击的文件路径和大小。失败时区分：需登录 Cookie / 平台不支持 / DRM 加密 / 网络中断 / 网盘错误，用中文说清楚。详细堆栈只在日志里，不塞给用户。
