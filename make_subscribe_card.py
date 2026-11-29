# -*- coding: utf-8 -*-
"""生成订阅卡片：公众号二维码（文东工作室）+ SkillPay 技能商店二维码。"""
import os
from PIL import Image, ImageDraw, ImageFont
import numpy as np
import cv2

BASE = os.path.dirname(os.path.abspath(__file__))
GZH_QR = os.path.join(BASE, "assets", "wendong-wechat-qrcode.png")
SHOP_QR = os.path.join(BASE, "assets", "wendong-studio-qrcode.png")

NAVY = (18, 38, 78)
ICE = (46, 130, 200)
GREY = (110, 120, 140)
LINE = (223, 231, 242)
FBD = "C:/Windows/Fonts/msyhbd.ttc"
FRG = "C:/Windows/Fonts/msyh.ttc"
W, H = 1200, 780


def f(size, bold=False):
    return ImageFont.truetype(FBD if bold else FRG, size)


def crop_qr(path, pad_ratio=0.04):
    """从公众号名片图里裁出二维码本体。"""
    buf = np.fromfile(path, dtype=np.uint8)
    img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    det = cv2.QRCodeDetector()
    data, pts, _ = det.detectAndDecode(img)
    if pts is None:
        raise SystemExit("QR not found in " + path)
    x, y, w, h = cv2.boundingRect(pts.astype(np.float32))
    pad = int(max(w, h) * pad_ratio)
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(img.shape[1], x + w + pad), min(img.shape[0], y + h + pad)
    crop = Image.fromarray(cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2RGB))
    print("decoded:", data)
    return crop


im = Image.new("RGB", (W, H), (250, 251, 253))
d = ImageDraw.Draw(im)

d.rounded_rectangle((16, 16, W - 16, H - 16), radius=28, fill=(255, 255, 255), outline=LINE, width=3)
d.rounded_rectangle((16, 16, W - 16, 132), radius=28, fill=NAVY)
d.rectangle((16, 96, W - 16, 132), fill=NAVY)
d.text((60, 46), "文东工作室 · 订阅通道", font=f(36, True), fill=(255, 255, 255))
d.text((62, 94), "国内外主流视频网站下载神器｜持续更新，欢迎关注订阅", font=f(22), fill=(150, 205, 250))

panels = [
    (60, "公众号 · 文东工作室", "扫码关注，更新日志与踩坑复盘先发这里", crop_qr(GZH_QR)),
    (660, "SkillPay · 技能商店", "一次订阅，后续站点适配与更新全部包含", Image.open(SHOP_QR).convert("RGB")),
]
for x, title, sub, qr in panels:
    d.rounded_rectangle((x, 172, x + 480, 636), radius=20, fill=(252, 253, 255), outline=LINE, width=3)
    d.text((x + 32, 200), title, font=f(28, True), fill=NAVY)
    d.text((x + 32, 244), sub, font=f(21), fill=GREY)
    size = 300
    qr = qr.resize((size, size), Image.LANCZOS)
    d.rounded_rectangle((x + 90, 292, x + 90 + size + 4, 292 + size + 4), radius=12, fill=(255, 255, 255))
    im.paste(qr, (x + 92, 294))
    d.text((x + 32, 604), "微信扫一扫 / 支付宝扫码", font=f(20), fill=ICE)

d.rounded_rectangle((60, 664, W - 60, 736), radius=16, fill=(240, 247, 255))
d.text((92, 684), "现在能下六个站，清单只会越来越长——想用的朋友，欢迎订阅", font=f(25, True), fill=ICE)

out = os.path.join(BASE, "assets", "wendong-studio-subscribe.png")
im.save(out)
print("saved", out, im.size)
