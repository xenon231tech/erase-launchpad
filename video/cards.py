#!/usr/bin/env python3
"""Title / stats / closing cards for the Erase Launchpad demo video.
Northbound Wealth style: warm paper, ink, teal accent, serif display.
All numbers are the real live values verified 8 Dec 2026 (see README)."""
import os
from PIL import Image, ImageDraw, ImageFont, ImageOps

WS = "/home/hatch/workspace/gnome-tavern-launchpad"
OUT = os.path.join(WS, "video")
W, H = 1920, 1080

PAPER = (252, 249, 244)
PAPER2 = (247, 241, 231)
INK = (20, 20, 20)
BODY = (44, 42, 39)
MUTED = (87, 83, 76)
TEAL = (94, 202, 183)
TEAL_INK = (27, 106, 93)
TEAL_SOFT = (219, 243, 238)
CORAL = (168, 64, 31)
LINE = (227, 219, 205)

SERIF_B = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"
SERIF_I = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SANS_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"


def font(path, size):
    return ImageFont.truetype(path, size)


def base():
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)
    # soft paper band at the bottom, like the site's paper-2 sections
    d.rectangle([0, H - 150, W, H], fill=PAPER2)
    d.line([(0, H - 150), (W, H - 150)], fill=LINE, width=2)
    return img, d


def center_text(d, y, text, f, fill):
    w = d.textlength(text, font=f)
    d.text(((W - w) / 2, y), text, font=f, fill=fill)
    return w


def paste_logo(img, cx, y, size):
    logo = Image.open(os.path.join(WS, "frontend/assets/logo.png")).convert("RGBA")
    logo = logo.resize((size, size), Image.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0, 0, size, size], radius=48, fill=255)
    # hard offset shadow, site style: 2px 2px 0 ink (scaled up for video)
    shadow = Image.new("RGBA", (size + 12, size + 12), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle([12, 12, size + 12, size + 12], radius=48, fill=INK + (255,))
    img.paste(shadow, (cx - size // 2, y), shadow)
    img.paste(logo, (cx - size // 2, y), mask)


def card_title():
    img, d = base()
    paste_logo(img, W // 2, 150, 280)
    center_text(d, 470, "Erase Launchpad", font(SERIF_B, 118), INK)
    center_text(d, 620, "Launch a token on Gno.land in one click.",
                font(SERIF_I, 54), TEAL_INK)
    center_text(d, 730, "BONDING-CURVE TOKEN LAUNCHER  ·  ONYX TESTNET",
                font(SANS_B, 30), MUTED)
    center_text(d, H - 100, "Gnome Tavern Hackathon  ·  DoraHacks",
                font(SANS, 30), MUTED)
    img.save(os.path.join(OUT, "card-title.png"))


def card_mobile():
    img, d = base()
    center_text(d, 18, "Works on your phone too.", font(SERIF_I, 48), TEAL_INK)
    shot = Image.open(os.path.join(OUT, "live-mobile-390.png")).convert("RGB")
    tw, th = 430, 930
    shot = shot.resize((tw, th), Image.LANCZOS)
    x, y = (W - tw) // 2, 90
    shadow = Image.new("RGB", (tw + 14, th + 14), INK)
    img.paste(shadow, (x + 4, y + 10))
    img.paste(shot, (x, y))
    img.save(os.path.join(OUT, "card-mobile.png"))


def card_stats():
    img, d = base()
    center_text(d, 90, "Live on chain", font(SERIF_B, 96), INK)
    center_text(d, 210, "as recorded on 8 December 2026 · Onyx testnet",
                font(SERIF_I, 40), TEAL_INK)
    # stats panel
    px, py, pw, ph = 260, 330, 1400, 300
    d.rounded_rectangle([px + 8, py + 8, px + pw + 8, py + ph + 8],
                        radius=28, fill=INK)
    d.rounded_rectangle([px, py, px + pw, py + ph], radius=28,
                        fill=(255, 255, 255), outline=INK, width=3)
    stats = [("TOKENS LAUNCHED", "3"), ("TRADES", "5"),
             ("VOLUME", "5.003034 GNOT"), ("FEES COLLECTED", "0.08003 GNOT")]
    col_w = pw // 4
    for i, (label, value) in enumerate(stats):
        cx = px + col_w * i + col_w // 2
        lw = d.textlength(label, font=font(SANS_B, 26))
        d.text((cx - lw / 2, py + 52), label, font=font(SANS_B, 26), fill=MUTED)
        vw = d.textlength(value, font=font(SERIF_B, 56))
        d.text((cx - vw / 2, py + 110), value, font=font(SERIF_B, 56), fill=INK)
        if i:
            d.line([(px + col_w * i, py + 50), (px + col_w * i, py + ph - 50)],
                   fill=LINE, width=2)
    center_text(d, 700,
                "Erase Coin (ERASE)  ·  price 0.037312 ugnot  ·  market cap 37.312284 GNOT  ·  +24.4% since launch",
                font(SERIF, 38), BODY)
    center_text(d, 780,
                "Moon Taco (TACO) 0.0310 ugnot  ·  Paper Plane (PAPER) 0.0300 ugnot — every token starts at 0.0300",
                font(SERIF, 36), MUTED)
    center_text(d, H - 100, "Every trade costs 1%, split 50/50 between the creator and the platform.",
                font(SANS, 30), MUTED)
    img.save(os.path.join(OUT, "card-stats.png"))


def card_closing():
    img, d = base()
    paste_logo(img, W // 2, 170, 220)
    center_text(d, 440, "Erase Launchpad", font(SERIF_B, 104), INK)
    center_text(d, 580, "Testnet play money only.", font(SERIF_I, 48), TEAL_INK)
    center_text(d, 700, "erase-launchpad-xenon231techs-projects.vercel.app",
                font(MONO, 40), BODY)
    center_text(d, 770,
                "gno.land/r/g1wxpdsh7kt77eg4pm4wc2jx9lm5q5afnx6y053r/erase_launchpad",
                font(MONO, 30), MUTED)
    center_text(d, H - 100, "Built for the Gnome Tavern Hackathon  ·  Gno.land  ·  DoraHacks",
                font(SANS, 30), MUTED)
    img.save(os.path.join(OUT, "card-closing.png"))


if __name__ == "__main__":
    card_title()
    card_mobile()
    card_stats()
    card_closing()
    print("cards done")
