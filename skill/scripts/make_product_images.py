#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成产品简介用图：Google Drive 实测文件清单 + 平台能力表格。数据来自 rclone ls 真实结果。"""
import os
from PIL import Image, ImageDraw, ImageFont

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(BASE, "assets")
os.makedirs(ASSETS, exist_ok=True)

FONT = "C:/Windows/Fonts/msyh.ttc"
FONT_B = "C:/Windows/Fonts/msyhbd.ttc"
def f(size, bold=False):
    return ImageFont.truetype(FONT_B if bold else FONT, size)

# 苹果风格配色
BG = (248, 248, 250)
WHITE = (255, 255, 255)
INK = (28, 28, 30)
SUB = (134, 134, 139)
LINE = (235, 235, 238)
BLUE = (0, 122, 255)
GREEN = (40, 190, 110)
RED = (255, 69, 58)
PURPLE = (175, 82, 222)
ORANGE = (255, 149, 0)
TEAL = (48, 176, 174)

# 真实数据（来自 rclone ls gdrive:视频下载）
FILES = [
    ("炮友怎么选 小奶狗 VS 老男人 少妇的答案太现实了.mp4", "YouTube", "223.6 MB"),
    ("美女少妇 双飞 经历 炮友带朋友入局 事后才怀疑他们早有预谋.mp4", "YouTube", "164.7 MB"),
    ("不要纠结黄乐是不是间谍.mp4", "TikTok", "47.3 MB"),
    ("真正的埃及人怎么看 欢迎来龙餐馆.mp4", "B站", "46.1 MB"),
    ("屯子里的模范标兵 灭建国诞生记.mp4", "抖音", "16.0 MB"),
    ("Video by jaychou.mp4", "Instagram", "7.5 MB"),
    ("Video by jimmychoo.mp4", "Instagram", "2.7 MB"),
    ("酱紫表 - 用小米手机上试一下 mirra.mp4", "X / Twitter", "2.6 MB"),
    ("Video by elletaiwan.mp4", "Instagram", "2.1 MB"),
]


def round_rect(d, box, r, fill, outline=None, width=1):
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)


def make_drive_image():
    W, H = 1320, 900
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    # 标题
    d.text((60, 38), "实测下载成果", font=f(40, True), fill=INK)
    d.text((60, 96), "全部文件已下载、合并并上传至 Google Drive「视频下载」目录", font=f(22), fill=SUB)
    # 卡片
    top, card_x, card_w = 160, 44, W - 88
    row_h = 60
    card_h = 90 + row_h * len(FILES)
    round_rect(d, (card_x, top, card_x + card_w, top + card_h), 22, WHITE,
               outline=(232, 232, 236), width=2)
    # 表头
    d.text((card_x + 32, top + 26), "文件名", font=f(19, True), fill=SUB)
    d.text((card_x + card_w - 330, top + 26), "来源平台", font=f(19, True), fill=SUB)
    d.text((card_x + card_w - 170, top + 26), "大小", font=f(19, True), fill=SUB)
    d.line((card_x + 24, top + 68, card_x + card_w - 24, top + 68), fill=LINE, width=2)

    y = top + 82
    for i, (name, platform, size) in enumerate(FILES):
        # 文件图标
        round_rect(d, (card_x + 30, y + 9, card_x + 58, y + 37), 7, RED)
        d.text((card_x + 36, y + 12), "▶", font=f(18, True), fill=WHITE)
        # 文件名（过长截断）
        disp = name if len(name) <= 42 else name[:40] + "…"
        d.text((card_x + 74, y + 12), disp, font=f(20), fill=INK)
        # 平台标签
        tag_color = {
            "YouTube": RED, "TikTok": INK, "B站": BLUE, "抖音": INK,
            "Instagram": PURPLE, "X / Twitter": INK,
        }.get(platform, SUB)
        tag_w = 118 if platform == "X / Twitter" else 92
        round_rect(d, (card_x + card_w - 330, y + 10,
                       card_x + card_w - 330 + tag_w, y + 38), 12,
                   (tag_color[0], tag_color[1], tag_color[2], 30) if False else
                   tuple(int(c * 0.12 + 245) for c in tag_color))
        d.text((card_x + card_w - 322, y + 12), platform, font=f(18, True), fill=tag_color)
        # 大小
        d.text((card_x + card_w - 170, y + 12), size, font=f(20), fill=SUB)
        if i < len(FILES) - 1:
            d.line((card_x + 24, y + 52, card_x + card_w - 24, y + 52), fill=LINE, width=1)
        y += row_h

    # 页脚
    d.text((60, H - 44), "文件大小与来源均来自真实下载记录 · 持续更新中", font=f(18), fill=SUB)
    out = os.path.join(ASSETS, "01-google-drive-results.png")
    img.save(out, "PNG")
    print("生成:", out)


PLATFORMS = [
    ("YouTube", "720p H.264 + 中文原声", "炮友怎么选 小奶狗 VS 老男人", "223.6 MB", RED),
    ("抖音", "1080p 高清无水印", "屯子里的模范标兵 灭建国诞生记", "16.0 MB", INK),
    ("哔哩哔哩 B站", "720p 音视频自动合并", "真正的埃及人怎么看 欢迎来龙餐馆", "46.1 MB", BLUE),
    ("TikTok", "720p 短视频", "不要纠结黄乐是不是间谍", "47.3 MB", INK),
    ("Instagram", "720p 短视频 / Reels", "Video by jaychou", "7.5 MB", PURPLE),
    ("X / Twitter", "720p 短视频", "酱紫表 - 用小米手机上试一下 mirra", "2.6 MB", INK),
]


def make_platform_image():
    W, H = 1320, 850
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((60, 38), "已实测支持的平台", font=f(40, True), fill=INK)
    d.text((60, 96), "六大主流平台端到端跑通 · 下载 → 合并 → 校验全流程", font=f(22), fill=SUB)

    x0, y0 = 44, 160
    col_w = (W - 88 - 3 * 24) // 2
    row_h = 180
    for i, (plat, quality, sample, size, color) in enumerate(PLATFORMS):
        col, row = i % 2, i // 2
        x = x0 + col * (col_w + 24)
        y = y0 + row * (row_h + 20)
        round_rect(d, (x, y, x + col_w, y + row_h), 20, WHITE,
                   outline=(232, 232, 236), width=2)
        # 平台色点 + 名称
        d.ellipse((x + 28, y + 28, x + 52, y + 52), fill=color)
        d.text((x + 66, y + 24), plat, font=f(28, True), fill=INK)
        # 勾选徽章
        badge = "已实测"
        bw = 88
        round_rect(d, (x + col_w - bw - 28, y + 26,
                       x + col_w - 28, y + 62), 16, (232, 250, 238))
        # 手绘对勾（避免字体缺字显示成方框）
        bx, by = x + col_w - bw - 16, y + 40
        d.line((bx, by, bx + 6, by + 6, bx + 17, by - 7), fill=GREEN, width=3)
        d.text((x + col_w - bw + 12, y + 30), badge, font=f(18, True), fill=GREEN)
        # 画质
        d.text((x + 28, y + 78), quality, font=f(19), fill=BLUE)
        # 代表视频
        disp = sample if len(sample) <= 30 else sample[:28] + "…"
        d.text((x + 28, y + 112), "代表作品：" + disp, font=f(18), fill=SUB)
        d.text((x + 28, y + 144), "实测大小 " + size, font=f(18), fill=SUB)

    # 底部提示条
    round_rect(d, (44, H - 92, W - 44, H - 36), 16, (232, 244, 255))
    d.text((68, H - 78), "新平台持续适配中 · 平台改版持续跟进 · 支持网站数量不断增加",
           font=f(21, True), fill=BLUE)
    out = os.path.join(ASSETS, "02-platform-support.png")
    img.save(out, "PNG")
    print("生成:", out)


if __name__ == "__main__":
    make_drive_image()
    make_platform_image()
