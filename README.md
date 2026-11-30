# 国内外主流视频网站下载神器

一条链接丢进去，高清 MP4 出来，自动归档 Google Drive，Telegram 和企业微信各回你一条消息。

**国内外六大平台端到端实测跑通**：YouTube、抖音、哔哩哔哩、X / Twitter、TikTok、Instagram。

> 这套东西最初是给我自己用的。那天 Codex 和 Antigravity 的额度被我一顿猛用清零，正好有视频要下，就顺手搭了这个下载器。现在它开源了，也上架了支付宝 SkillPay。

![Google Drive 实测下载成果](assets/01-google-drive-results.png)

![已实测支持的平台](assets/02-platform-support.png)

十个文件躺在 Google Drive 的「视频下载」目录里，最大的 223.6MB，最小的 2.1MB，全是丢一次链接跑出来的。

---

## 为什么它不是「复制粘贴视频地址」那么简单

下面这几段是踩坑踩出来的，每一条都对应代码里的一个实现。

### 第一步不是下载，是洗澡

不少下载失败，死在链接上。

Instagram 的分享链接后面跟着一串追踪参数，带着它去请求，十有八九先跳登录页。现在的做法是把这段 query 整个摘掉再发请求，撞上匿名限流的概率立刻小一大截。

YouTube、B 站这类带业务参数的不能一刀切，规矩是白名单：只留 `v`、`list`、`t` 这些真正定位视频的键，其余 `utm` 开头的统统剔掉。白名单比黑名单可靠——平台哪天加个新参数，也不至于把视频本身删没了。

### 格式怎么选，坑在这儿

yt-dlp 的默认选择器很聪明，但聪明不等于懂人。

- **YouTube** 锁 720p 的 H.264 加中文音轨（`bv*[height<=720][vcodec^=avc1][ext=mp4]+ba[ext=m4a][language*=zh]`，逐级回退）。理由是兼容性最好：旧手机、旧播放器、微信内置播放器全都能吃。4K 的 VP9 / AV1 当然更清晰，代价是一半设备放不出来。
- **抖音** 直接取它 1080p 的 H.264 直出流（`bv*[vcodec^=h264][height>=1080]`），有专门的选择器。
- **B 站** 是 DASH 结构，视频和音频是两条流，视频常是 m4s 分片，必须分别下载再合并，中间少一步就是一条没有声音的画面。

### 抖音的 403，跟 cookie 没关系

这一段值点钱。

抖音此前一直报 403，网上教程清一色让你导出浏览器 cookie。实测走不通：新版 Chrome 的 cookie 上了 App-Bound Encryption，离线解不开，导出工具拿回来一堆密文。

真因是请求头上少了一个签名 `x-secsdk-web-signature`，少了它服务器连脚本内容都不给。这跟 `a_bogus` 是两回事，网上把它俩混着讲，越看越偏。

解法是换一个社区维护的 yt-dlp 补丁分支（[viking1304/yt-dlp@douyin-fix](https://github.com/viking1304/yt-dlp)，PR #17826），它把这段签名补上了，不用 cookie 也能直出 1080p 的 H.264。补丁版单独装在一个目录里，只喂给抖音链接，YouTube 那些还走原版，两个版本共用同一个命令入口。

### 合并、取名、上传

音视频都落到本地之后交给 ffmpeg。这一步不重新编码，`-c copy` 直接封装进 MP4，画质一点不掉。

文件名是个隐形坑。Windows 不认问号、冒号、竖线、星号这些字符，网盘那边另有规矩。最难受的是问号：rclone 在 Windows 下会把带问号的文件名当成通配符，回头报一句 `directory not found`，人看着一头雾水。所以统一过一遍——特殊字符按空格替掉，连续空白压成一个，首尾的点和空格去掉，长度截到 120 字以内。

上传完不急着报成功，先比一遍云端文件大小和本地字节数，差值超过 1KB 就算失败。

### 稳，是磨出来的

B 站那条 46MB 的视频，头一回下到一半连接被重置（10054），加了退避重试之后第二回老老实实下完了：视频流 40.8MB 先落地，音频流慢慢爬了九分钟，全程没断。

那次之后重试参数固定下来：单条流重试 15 次、分片重试 15 次、每次退避 2 秒、并发分片压到 2、socket 超时给到 30 秒。朴素，但管用。

还省了一笔看不见的开销：以前取标题要单独发一次请求，再下载一次，等于把同一条链接戳两遍，平台看着就像异常流量。现在用 `--write-info-json` 顺带把元数据写下来，标题从本地 json 里读，请求数砍掉一半。

失败也不再甩一句英文报错。现在提示会说人话：网络断了、平台要登录、这个站不支持、这个视频有加密，一眼就懂。

### 通知也翻过车

Telegram 用长轮询拿消息，offset 得自己维护还得落盘，进程重启从上次的位置接着读，否则同一批链接会被反复下载。同时跑两份进程的时候，两边抢同一个 offset，Telegram 直接回 409 冲突，谁都收不到。现在只跑单实例，启动前先确认旧的退干净了。

通知是双通道：Telegram 回执给发链接的人，企业微信群留档。哪边挂了都不影响另一边。

---

## 两种用法

### 用法一：一行命令（推荐先试这个）

不需要 Telegram，也不需要 Google Drive。

```bash
python skill/scripts/download_video.py "<视频链接>" --out ./downloads
```

### 用法二：常驻机器人

发一个视频链接给 Telegram Bot，本机自动下载、上传 Google Drive，并通知你和企业微信群。

```
Telegram 发链接
   ↓
长轮询收到消息（校验用户 ID 白名单）
   ↓
yt-dlp 下载（720p H.264 + 中文原声，抖音直出 1080p）
   ↓
文件名清洗（去掉问号等非法字符）
   ↓
rclone 上传 Google Drive「视频下载」文件夹 + 大小校验
   ↓
Telegram 私聊通知 + 企业微信群机器人通知
```

---

## 安装

```bash
pip install -r requirements.txt
```

- Python 3.13+
- [yt-dlp](https://github.com/yt-dlp/yt-dlp)、imageio-ffmpeg（提供 ffmpeg）
- [rclone](https://rclone.org/)（机器人模式需要，先配置好名为 `gdrive` 的 remote）

## 配置（机器人模式）

1. 复制 `.env.example` 为 `.env`
2. 填入：
   - `TELEGRAM_TOKEN`：Bot Token（找 @BotFather 申请）
   - `ALLOWED_CHAT_IDS`：允许使用的用户 ID
   - `WECOM_WEBHOOK`：企业微信群机器人 Webhook 地址
3. 按需修改 `config.py` 中的工具路径、目标文件夹、格式策略

`.env` 含敏感凭据，已被 `.gitignore` 排除，不会上传。

## 运行

```bash
python bot.py
```

日志输出到 `logs/bot_YYYYMMDD.log`。

开机自启（Windows）：把 `启动机器人.vbs` 的副本放进启动文件夹 `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup`，它用 `pythonw` 静默运行不弹窗口。

---

## 项目结构

```
bot.py                 主程序：Telegram 轮询、任务队列、下载上传、通知
config.py              配置读取（从 .env 加载凭据，不含明文）
OPERATIONS.md          操作手册与故障排查
.env.example           凭据模板
skill/                 可独立安装的 Skill 包（SKILL.md + 脚本 + 参考文档）
  SKILL.md
  scripts/download_video.py
  references/setup.md
  references/supported-sites.md
docs/
  公众号文章-国内外主流视频网站下载神器.md   项目长文版介绍
  article-cover.png
assets/                实测截图、平台支持表、订阅二维码
```

## 支持的平台

yt-dlp 生态覆盖 1700+ 站点，本项目端到端实测跑通的是六个：YouTube、抖音、哔哩哔哩、X / Twitter、TikTok、Instagram——国内国外都有。DRM 加密的付费流媒体（Netflix、Disney+ 等）不支持。

没跑通的站不写进支持列表——比如爱奇艺，接口能拿到 tvid 和 vid，但所有清晰度都标着 `drmType=1`（加密），就只能老实写「暂不支持」。

---

## 订阅与持续更新

平台页面结构经常变，新站点也不断出现。这个项目会持续做三件事：

1. **新增站点适配** —— 把更多主流平台纳入支持清单
2. **跟进平台改版** —— 平台一变就修，保持已有站点可用
3. **沉淀稳定性经验** —— 把遇到的限流、403、网络坑逐个解掉

订阅期内，后续的适配和更新都算在里头，不用二次掏钱。

### 订阅方式

![文东工作室订阅通道](assets/wendong-studio-subscribe.png)

**① 微信公众号「文东工作室」**

![微信公众号二维码](assets/wendong-wechat-qrcode.png)

微信扫一扫上面的二维码，或在微信里直接搜索公众号 **文东工作室** 关注。新平台的适配记录、踩坑复盘、工具更新日志，都会先发在公众号，再同步到本仓库和 SkillPay 商店。

**② 支付宝 SkillPay（工具本体订阅）**

![文东工作室 SkillPay 技能商店](assets/wendong-studio-qrcode.png)

扫码进入文东工作室的 SkillPay 技能商店，可直接订阅本工具（一次性订阅，后续更新免费拿）。同一商店里还有适配 Codex、WorkBuddy、Claude Code、Cursor 的其他实用 Skill。

> 想第一时间知道「又多支持了一个站」，关注公众号就够了。

---

## 完整长文版

项目的完整技术长文已于 2026-11-30 正式发布：**[阅读原文：国内外主流视频网站下载神器](https://mp.weixin.qq.com/s/ZlatQTZxuHc0j66ZeyseqQ)**（微信公众号「文东工作室」，作者文東哥哥）。仓库内也存了一份图文存档：[docs/公众号文章-国内外主流视频网站下载神器.md](docs/公众号文章-国内外主流视频网站下载神器.md)，配图与数据更完整。

## 免责声明

本项目仅供学习与个人备份使用，请只下载你有权下载的内容，遵守目标平台的服务条款与著作权规定。

## License

MIT
