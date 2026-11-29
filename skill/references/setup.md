# 依赖安装

## 1. Python 3.9+

确认可用：`python --version`。

## 2. yt-dlp 与 ffmpeg

```bash
python -m pip install -U yt-dlp imageio-ffmpeg
```

- `yt-dlp`：下载核心。
- `imageio-ffmpeg`：自带 ffmpeg 二进制，脚本会自动找到，无需单独装系统 ffmpeg。

## 3. Node.js 20+（YouTube 需要）

YouTube 的 403 挑战求解依赖 Node.js。安装后确认 `node --version` 可用。脚本已自动注入 EJS 求解参数，无需额外配置。

## 4. 抖音补丁版（可选，但推荐）

抖音原版 yt-dlp 会因缺少 `x-secsdk-web-signature` 签名报 403。社区补丁版无需 cookie 即可直出 1080p。

```bash
# 装到独立目录, 不影响 YouTube 用的原版
python -m pip install --target <补丁目录> "git+https://github.com/viking1304/yt-dlp@douyin-fix"

# 然后设置环境变量指向该目录
# Windows PowerShell:
$env:DOUYIN_YTDLP_DIR = "补丁目录绝对路径"
# macOS / Linux:
export DOUYIN_YTDLP_DIR="/path/to/patch"
```

不装补丁版时，抖音链接会走原版 yt-dlp，成功率下降但脚本仍可运行。

## 可选环境变量

| 变量 | 作用 | 默认 |
|---|---|---|
| `PYTHON_BIN` | Python 解释器路径 | 当前解释器 |
| `DOUYIN_YTDLP_DIR` | 抖音补丁版目录 | 未设置 |
| `DOWNLOAD_TIMEOUT` | 单链接超时秒数 | 3600 |

## 验证安装

```bash
python -m yt_dlp --version
python scripts/download_video.py "https://www.youtube.com/watch?v=..." --out ./downloads
```

看到一行 `{"ok": true, ...}` 即表示环境就绪。
