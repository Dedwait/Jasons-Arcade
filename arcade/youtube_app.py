"""ViceTube on the in-game TV, direct to the TV picture.

The Arcade's ViceTube tile runs this module. It searches with yt-dlp,
plays the chosen video with ffmpeg, and writes the decoded RGBA frames
straight into the TV shared memory Local\\PS2VI-TV (no window, no capture).
Audio goes to the Windows audio device through waveOut.

Controls:
  Controller: D-pad / left stick move, A select/type/play, B back, X pause/play,
  Y search, LB/RB skip 15 s, hold LT/RT to rewind/fast forward, Menu (Start)
  starts a search / acts as Enter, Up/Down or right stick up/down volume,
  View (the two overlapping squares button) switches true fullscreen on/off.
  While a video plays, Y switches 60 fps mode on/off (true fullscreen only).
  Keyboard and mouse: type to search, arrows/Enter/Esc/Space, click results
  and player controls. The mouse is read with raw input and drawn as a white
  pointer on the TV picture, so it works on every page in both controller and
  keyboard/mouse mode. The mouse Back side button (button 4) goes back on every
  page, like B. Mouse speed is 4x (change it with mouse-speed.txt in the Arcade
  folder or PS2VI_MOUSE_SPEED). The two side videos on the search screen can be
  selected with the controller (left/right from the keyboard edges, or up from
  the first/last preview) or clicked with the mouse; A or a click plays that
  video. Hold LT+Down (1 s) or LB+RB+L3+R3 (2 s), or press the Arcade key, to
  close ViceTube and return to the game. F (while a video plays) or the
  controller View button toggles true fullscreen on the player's monitor;
  F11 also still works, like the emulators. P toggles 60 fps mode while a
  video plays; 60 fps mode only plays at up to 60 fps while true fullscreen
  is on.
"""
import ctypes
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.request
from ctypes import wintypes

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps

try:
    import cv2
except Exception:
    cv2 = None

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1920, 1080
SHM_NAME = "Local\\PS2VI-TV"
SHM_MAGIC = 0x54563250
SHM_HEADER = 64

CACHE_DIR = os.path.join(HERE, "youtube-cache")
MAX_RESULTS = 60
SEARCH_BATCH = 50
MAX_SEARCH_RESULTS = 300
VISIBLE_ROWS = 5
ROW_H, ROW_GAP = 136, 12
RESULTS_Y = 262
# Fallback previews used when the daily list cannot be fetched yet.
FALLBACK_PREVIEWS = [
    {"id": "9ThrDd7O60Y", "title": "*NEW* GTA 6 UNLIMITED MONEY GLITCH: DUPLICATE $1,000,000 IN SECONDS!! (NEW METHOD)", "channel": "MrDalekJD", "duration": 612},
    {"id": "TdUgaPjW8SM", "title": "GTA 6 Voice Actors Just Hinted At DLC...", "channel": "InkTV", "duration": 629},
    {"id": "dhKLwVqYbk8", "title": "I Robbed 7 VAULTS SOLO in GTA 6", "channel": "Lucky Chamu", "duration": 3769},
    {"id": "J9YphctB_IQ", "title": "About Drift Cars in GTA 6...", "channel": "BlackPanthaa", "duration": 1715},
    {"id": "VQRLujxTm3c", "title": "Grand Theft Auto VI Trailer 2", "channel": "Rockstar Games", "duration": 167},
    {"id": "QdBZY2fkU-0", "title": "Grand Theft Auto VI Trailer 1", "channel": "Rockstar Games", "duration": 91},
]
PREVIEW_Y = 782
PREVIEW_W = 271
PREVIEW_THUMB_H = 153
PREVIEW_CARD_H = 209
PREVIEW_GAP = 32
PREVIEW_COUNT = 6
# YouTube search results for "GTA 6", uploaded today (filter sp=EgIIAg==).
PREVIEW_SEARCH_URL = "https://www.youtube.com/results?search_query=GTA+6&sp=EgIIAg%3D%3D"
# "Vodka" bubble and Vodka GTA 6 previews: today and this week filters.
VODKA_QUERY = "Vodka GTA 6"
VODKA_DAY_URL = "https://www.youtube.com/results?search_query=Vodka+GTA+6&sp=EgIIAg%3D%3D"
VODKA_WEEK_URL = "https://www.youtube.com/results?search_query=Vodka+GTA+6&sp=EgIIAw%3D%3D"
VODKA_DAY_RESULTS = 6
PREVIEW_CACHE_VERSION = 2
# Fixed left preview card: https://www.youtube.com/watch?v=JcNo9seBYdc
FIXED_LEFT_PREVIEW = {
    "id": "JcNo9seBYdc",
    "title": "VODKA 8.0 CHANGED EVERYTHING! MASSIVE FPS BOOST! RTX 5060 | GTA VI",
    "channel": "Alltar",
    "duration": 71,
}
# Used for the far-right preview only if today's Vodka GTA 6 lookup fails.
VODKA_FALLBACK_PREVIEW = {
    "id": "fj91o8QzO1Q",
    "title": "VODKA Finally Made Room for GTA 6 on 8 GB Cards",
    "channel": "Undocumented Behavior",
    "duration": 634,
}
PREVIEWS_FILE = os.path.join(CACHE_DIR, "previews.json")
KEYWORDS = ["Vodka", "Gaming", "GTA 6", "Sports", "Music", "Sexy Girls",
            "Podcasts", "Funny Videos", "Things Blowing Up"]
KEYWORD_FONT = 26
KEYWORD_H = 42
KEYWORD_GAP = 14
KEYWORD_CY = 183
# Search box: top row beside the logo on the search screen, second row on other screens.
SEARCH_BOX_TOP = (396, 40, 1830, 116)
SEARCH_BOX_ROW = (140, 130, 1780, 236)
# Muted looping YouTube Shorts on the left and right of the search screen.
SIDE_VIDEO_ID = "yY1HpajYFAk"
SIDE_VIDEO_ID_RIGHT = "j8qti9oJ0GY"
# First frame of each Short, shown in the frame until the video starts.
SIDE_VIDEO_STILL = os.path.join(HERE, "youtube-side-left.jpg")
SIDE_VIDEO_STILL_RIGHT = os.path.join(HERE, "youtube-side-right.jpg")
SIDE_VIDEO_X = 67
SIDE_VIDEO_X_RIGHT = 1583
SIDE_VIDEO_Y = 269
SIDE_VIDEO_W = 270
SIDE_VIDEO_H = 480
SIDE_VIDEO_RADIUS = 18
SIDE_VIDEO_INTERVAL = 0.033
KB_HIDE_SECONDS = 5.0
CURSOR_IDLE_SECONDS = 4.0
MOUSE_SPEED = 4.0


def _mouse_speed():
    """Mouse speed: MOUSE_SPEED, or the number in PS2VI\\Arcade\\mouse-speed.txt (or PS2VI_MOUSE_SPEED)."""
    speed = MOUSE_SPEED
    try:
        path = os.path.join(HERE, "mouse-speed.txt")
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    s = line.strip()
                    if not s or s.startswith("#"):
                        continue
                    try:
                        v = float(s.split()[0])
                        if 0.25 <= v <= 20.0:
                            speed = v
                    except ValueError:
                        pass
                    break
    except Exception:
        pass
    try:
        env = os.environ.get("PS2VI_MOUSE_SPEED")
        if env:
            v = float(env)
            if 0.25 <= v <= 20.0:
                speed = v
    except Exception:
        pass
    return speed
OVERLAY_SECONDS = 3.0
SEEK_STEP = 15.0
SCRUB_STEP = 30.0
SCRUB_INTERVAL = 0.65
DEFAULT_VOLUME = 80

USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
# Pick a stream that this PC can decode smoothly at up to 60 frames per second.
# 1440p AV1 and 30 fps VP9 decode fast enough; 60 fps 1440p VP9 is too slow and causes
# stutter, so in that case use the 1080p stream instead.
FORMAT_SELECTOR = ("bv*[height>=1300][height<=1440][vcodec^=av01]+ba/"
                   "bv*[height>=1300][height<=1440][vcodec^=vp9][fps<=30]+ba/"
                   "bv*[height<=1080][vcodec^=avc1]+ba[ext=m4a]/"
                   "bv*[height<=1080][vcodec^=vp9]+ba/"
                   "bv*[height<=1080]+ba/b[height<=1080]/b")
FALLBACK_FORMAT_SELECTOR = ("bv*[height<=1080][vcodec^=avc1]+ba[ext=m4a]/"
                            "bv*[height<=1080]+ba/b[height<=1080]/b")
# 60 fps mode (true fullscreen only): prefer a 50/60 fps stream. 1440p AV1 60 and
# 1080p H.264 60 decode fast enough; 60 fps 1440p VP9 is too slow and causes stutter.
FORMAT_SELECTOR_60 = ("bv*[height>=1300][height<=1440][vcodec^=av01][fps>=50]+ba/"
                      "bv*[height<=1080][vcodec^=avc1][fps>=50]+ba[ext=m4a]/"
                      "bv*[height<=1080][fps>=50]+ba/"
                      + FORMAT_SELECTOR)
MAX_PLAY_RETRIES = 2
CREATE_NO_WINDOW = 0x08000000

# XInput buttons (Xbox layout)
UP, DOWN, LEFT, RIGHT = 0x0001, 0x0002, 0x0004, 0x0008
START_BTN, BACK_BTN = 0x0010, 0x0020
L3, R3, LB, RB = 0x0040, 0x0080, 0x0100, 0x0200
A_BTN, B_BTN, X_BTN, Y_BTN = 0x1000, 0x2000, 0x4000, 0x8000
FULLSCREEN_KEY = "F"
FULLSCREEN_VK = 0x46  # F while a video plays
FULLSCREEN_BTN = BACK_BTN  # View button (two overlapping squares)
FPS60_KEY = "P"
FPS60_VK = 0x50  # P (F10 is Vodka's own settings overlay)
FPS60_BTN = Y_BTN  # controller Y while a video plays
LEAVE_COMBO = LB | RB | L3 | R3
BACK_HOLD_MS = 1000
COMBO_HOLD_MS = 2000

# ------------------------------------------------------------------ tools


def _tool_candidates(name, env_name):
    out = []
    if os.environ.get(env_name):
        out.append(os.environ[env_name])
    out.append(os.path.join(HERE, "bin", name))
    found = shutil.which(name)
    if found:
        out.append(found)
    return out


def youtube_tools(log=None):
    """Return (yt-dlp.exe, ffmpeg.exe) or None when a tool is missing."""
    ytdlp = None
    for p in _tool_candidates("yt-dlp.exe", "JASONS_ARCADE_YTDLP"):
        if p and os.path.isfile(p):
            ytdlp = p
            break
    ffmpeg = None
    for p in _tool_candidates("ffmpeg.exe", "JASONS_ARCADE_FFMPEG"):
        if p and os.path.isfile(p):
            ffmpeg = p
            break
    if not ffmpeg:
        try:
            import imageio_ffmpeg
            p = imageio_ffmpeg.get_ffmpeg_exe()
            if p and os.path.isfile(p):
                ffmpeg = p
        except Exception:
            pass
    if not ytdlp or not ffmpeg:
        if log:
            log("ViceTube tools missing: yt-dlp={} ffmpeg={}".format(ytdlp, ffmpeg))
        return None
    return ytdlp, ffmpeg


def _hidden_popen(args, stdout=None, stderr=None):
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0
    return subprocess.Popen(
        args, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
        startupinfo=si, creationflags=CREATE_NO_WINDOW,
    )


_COOKIE_ERR_WORDS = ("cookie", "decrypt", "database", "permission", "access is denied")


def _ytdlp_auth_args():
    """Cookies for YouTube: env file, local cookies.txt, or Firefox cookies."""
    path = os.environ.get("JASONS_ARCADE_COOKIES")
    if path and os.path.isfile(path):
        return ["--cookies", path]
    local = os.path.join(HERE, "cookies.txt")
    if os.path.isfile(local):
        return ["--cookies", local]
    appdata = os.environ.get("APPDATA") or ""
    if appdata and os.path.isfile(os.path.join(appdata, "Mozilla", "Firefox", "profiles.ini")):
        return ["--cookies-from-browser", "firefox"]
    return []


def _run_ytdlp_text(ytdlp, args, timeout=90):
    """Run yt-dlp and return (error, stdout). Retries without cookies if the
    cookie source itself fails to load."""
    auth = _ytdlp_auth_args()
    tries = [auth, []] if auth else [[]]
    last_err = "yt-dlp failed"
    for extra in tries:
        proc = _hidden_popen([ytdlp, "--no-warnings"] + extra + args,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            try:
                proc.communicate(timeout=5)
            except Exception:
                pass
            return "yt-dlp timed out", None
        if proc.returncode == 0:
            return None, (out or b"").decode("utf-8", "ignore")
        msg = (err or b"").decode("utf-8", "ignore").strip().splitlines()
        last_err = msg[-1] if msg else "yt-dlp failed"
        if extra and not any(w in last_err.lower() for w in _COOKIE_ERR_WORDS):
            break
    return last_err, None


def _kill_proc(proc):
    if proc is None:
        return
    try:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                proc.kill()
    except Exception:
        pass
    try:
        if proc.stdout:
            proc.stdout.close()
    except Exception:
        pass
    try:
        if proc.stderr:
            proc.stderr.close()
    except Exception:
        pass


# ------------------------------------------------------------------ fonts and colors


FONT_DIR = os.path.join(
    os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows",
    "Fonts",
)
_FONTS = {}


def F(kind, size):
    key = (kind, size)
    if key not in _FONTS:
        names = {
            "bold": ["segoeuib.ttf", "arialbd.ttf"],
            "regular": ["segoeui.ttf", "arial.ttf"],
            "light": ["segoeuil.ttf", "segoeui.ttf", "arial.ttf"],
            "mono": ["consolab.ttf", "courbd.ttf", "arialbd.ttf"],
        }
        f = None
        for name in names.get(kind, names["regular"]):
            path = os.path.join(FONT_DIR, name)
            if os.path.exists(path):
                try:
                    f = ImageFont.truetype(path, size)
                    break
                except Exception:
                    pass
        if f is None:
            f = ImageFont.load_default()
        _FONTS[key] = f
    return _FONTS[key]


TEXT = (246, 242, 255, 255)
SUB = (196, 190, 222, 255)
HINT_BLUE = (96, 168, 255, 255)
DIM = (160, 158, 184, 255)
ACCENT = (188, 162, 255, 255)
PINK = (255, 45, 170, 255)
WHITE = (240, 240, 248, 255)
DARK = (20, 18, 30, 255)
RED = (225, 52, 52, 255)

_BG = None
BG_IMAGE = os.path.join(HERE, "youtube-bg.jpg")
HEADER_LOGO = os.path.join(HERE, "youtube-logo.png")
HEADER_LOGO_H = 76
HEADER_LOGO_X = 90
HEADER_LOGO_Y = 40
_HEADER_LOGO = None
_HEADER_LOGO_LOADED = False


def header_logo():
    """Pink ViceTube logo for the header, cached at header size."""
    global _HEADER_LOGO, _HEADER_LOGO_LOADED
    if not _HEADER_LOGO_LOADED:
        _HEADER_LOGO_LOADED = True
        try:
            with Image.open(HEADER_LOGO) as src:
                logo = src.convert("RGBA")
            w = max(1, int(round(logo.width * HEADER_LOGO_H / float(logo.height))))
            _HEADER_LOGO = logo.resize((w, HEADER_LOGO_H), Image.LANCZOS)
        except Exception:
            _HEADER_LOGO = None
    return _HEADER_LOGO


def background():
    global _BG
    if _BG is None:
        img = None
        if os.path.isfile(BG_IMAGE):
            try:
                with Image.open(BG_IMAGE) as src:
                    img = ImageOps.fit(src.convert("RGB"), (W, H), method=Image.LANCZOS,
                                       centering=(0.5, 0.5))
                _BG = img.convert("RGBA")
            except Exception:
                _BG = None
        if _BG is None:
            top, bot = (26, 14, 62), (5, 3, 12)
            grad = Image.new("RGB", (1, H))
            for y in range(H):
                t = (y / (H - 1)) ** 0.85
                grad.putpixel((0, y), tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))
            _BG = grad.resize((W, H)).convert("RGBA")
    return _BG


def format_time(seconds):
    try:
        seconds = int(max(0, seconds))
    except Exception:
        return "0:00"
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return "{}:{:02d}:{:02d}".format(h, m, s)
    return "{}:{:02d}".format(m, s)


def fit_text(draw, text, f, max_w):
    text = str(text or "")
    if draw.textlength(text, font=f) <= max_w:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if draw.textlength(text[:mid] + "...", font=f) <= max_w:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + "..."


def wrap_text(draw, text, f, max_w, max_lines=2):
    words = str(text or "").split()
    lines, cur = [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if draw.textlength(trial, font=f) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
            if len(lines) >= max_lines:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if len(lines) == max_lines:
        used = " ".join(lines)
        if len(used) < len(" ".join(str(text or "").split())):
            lines[-1] = fit_text(draw, lines[-1] + " ...", f, max_w)
    return lines


def pill(draw, x, y, label, size=25, tri=None):
    f = F("bold", max(16, size - 4))
    tw = draw.textlength(label, font=f) if label else 0
    h = size + 12
    w = max(h, int(tw) + 26)
    # "key" marks a keyboard key: a square chip with slightly rounded corners,
    # to stand apart from the round controller button chips.
    r = max(6, h // 5) if tri == "key" else h // 2
    draw.rounded_rectangle([x, y - h // 2, x + w, y + h // 2], radius=r, fill=(238, 238, 246, 255))
    cx = x + w // 2
    if tri == "left":
        draw.polygon([(cx - 7, y), (cx + 6, y - 8), (cx + 6, y + 8)], fill=(20, 20, 30, 255))
    elif tri == "right":
        draw.polygon([(cx + 7, y), (cx - 6, y - 8), (cx - 6, y + 8)], fill=(20, 20, 30, 255))
    elif tri == "down":
        draw.polygon([(cx, y + 7), (cx - 8, y - 6), (cx + 8, y - 6)], fill=(20, 20, 30, 255))
    elif tri == "up":
        draw.polygon([(cx, y - 7), (cx - 8, y + 6), (cx + 8, y + 6)], fill=(20, 20, 30, 255))
    else:
        draw.text((cx, y - 1), label, font=f, fill=(20, 20, 30, 255), anchor="mm")
    return x + w


_HINT_ICON_CACHE = {}


def _hint_icon(kind, h=26, color=(222, 222, 236, 255)):
    """Small line-art keyboard or controller icon for the hint bar."""
    key = (kind, h, color)
    icon = _HINT_ICON_CACHE.get(key)
    if icon is not None:
        return icon
    path = os.path.join(HERE, "hint-{}.png".format(kind))
    if os.path.isfile(path):
        try:
            mask = Image.open(path).convert("L")
            w = max(1, int(round(mask.width * h / float(mask.height))))
            mask = mask.resize((w, h), Image.LANCZOS)
            img = Image.new("RGBA", (w, h), (color[0], color[1], color[2], 0))
            img.putalpha(mask)
            _HINT_ICON_CACHE[key] = img
            return img
        except Exception:
            pass
    s = 4
    if kind == "keyboard":
        w = int(round(h * 1.75))
        img = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        lw = max(2, int(round(h * 0.09))) * s
        x0, y0 = int(w * s * 0.09), int(h * s * 0.20)
        x1, y1 = int(w * s * 0.91), int(h * s * 0.80)
        d.rounded_rectangle([x0, y0, x1, y1], radius=int(h * s * 0.16),
                            outline=color, width=lw)
        r = max(2, int(round(h * 0.05))) * s
        for cx in (0.31, 0.50, 0.69):
            px, py = int(w * s * cx), int(h * s * 0.43)
            d.ellipse([px - r, py - r, px + r, py + r], fill=color)
        sx0, sx1 = int(w * s * 0.33), int(w * s * 0.67)
        sy = int(h * s * 0.63)
        bar = max(1, int(round(h * 0.045)) * s)
        d.rounded_rectangle([sx0, sy - bar, sx1, sy + bar], radius=bar, fill=color)
    else:
        w = int(round(h * 1.62))
        img = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([int(w * s * 0.10), int(h * s * 0.20),
                             int(w * s * 0.90), int(h * s * 0.64)],
                            radius=int(h * s * 0.20), fill=color)
        d.ellipse([int(w * s * 0.05), int(h * s * 0.40),
                   int(w * s * 0.40), int(h * s * 0.94)], fill=color)
        d.ellipse([int(w * s * 0.60), int(h * s * 0.40),
                   int(w * s * 0.95), int(h * s * 0.94)], fill=color)
        clear = (0, 0, 0, 0)
        cx, cy = int(w * s * 0.28), int(h * s * 0.51)
        arm = int(h * s * 0.085)
        thick = max(2, int(h * s * 0.052))
        d.rectangle([cx - arm, cy - thick, cx + arm, cy + thick], fill=clear)
        d.rectangle([cx - thick, cy - arm, cx + thick, cy + arm], fill=clear)
        r = max(2, int(h * s * 0.045))
        for bx, by in ((0.68, 0.45), (0.77, 0.56)):
            px, py = int(w * s * bx), int(h * s * by)
            d.ellipse([px - r, py - r, px + r, py + r], fill=clear)
    img = img.resize((w, h), Image.LANCZOS)
    _HINT_ICON_CACHE[key] = img
    return img


def _paste_hint_icon(draw, x, y, kind):
    icon = _hint_icon(kind)
    top = int(round(y - icon.height / 2.0))
    im = getattr(draw, "_image", None) or getattr(draw, "im", None)
    if im is not None and im.mode == "RGBA":
        im.alpha_composite(icon, (int(x), top))
    elif im is not None:
        im.paste(icon, (int(x), top), icon)


def fullscreen_hints(fullscreen_on=False, fps60=False):
    """Hint bar pieces for fullscreen (keyboard + controller), plus the 60 fps
    toggle (keyboard + controller) only while true fullscreen is on."""
    segs = [
        ("gap", None, None),
        ("pill", FULLSCREEN_KEY, "key"), ("icon", "keyboard", None),
        ("space", None, None), ("text", "or", None), ("space", None, None),
        ("pill", "View", None), ("icon", "controller", None),
        ("space", None, None), ("text", "Fullscreen", None),
    ]
    if fullscreen_on:
        segs += [
            ("gap", None, None),
            ("pill", FPS60_KEY, "key"), ("icon", "keyboard", None),
            ("space", None, None), ("text", "or", None), ("space", None, None),
            ("pill", "Y", None), ("icon", "controller", None),
            ("space", None, None),
            ("text0", "60 FPS ", None),
            ("text0", "off", None if fps60 else HINT_BLUE),
            ("text0", "/", None),
            ("text0", "on", HINT_BLUE if fps60 else (244, 242, 252, 255)),
        ]
    return segs


def layout_hint_segments(draw, segments, f, pill_size=25):
    width = 0
    for kind, val, tri in segments:
        if kind == "pill":
            pf = F("bold", max(16, pill_size - 4))
            tw = draw.textlength(val, font=pf) if val else 0
            width += max(pill_size + 12, int(tw) + 26) + 8
        elif kind == "text":
            width += draw.textlength(val, font=f) + 8
        elif kind == "text0":
            width += draw.textlength(val, font=f)
        elif kind == "icon":
            width += _hint_icon(val).width + 4
        elif kind == "space":
            width += 9
        elif kind == "gap":
            width += 22
        elif kind == "gap2":
            width += 40
    return width


def draw_hint_segments(draw, x, y, segments, f, pill_size=25,
                       text_color=(222, 222, 236, 255)):
    for kind, val, tri in segments:
        if kind == "pill":
            x = pill(draw, x, y, val, size=pill_size, tri=tri) + 8
        elif kind == "text":
            draw.text((x, y - 1), val, font=f, fill=tri if tri else text_color, anchor="lm")
            x += draw.textlength(val, font=f) + 8
        elif kind == "text0":
            draw.text((x, y - 1), val, font=f, fill=tri if tri else text_color, anchor="lm")
            x += draw.textlength(val, font=f)
        elif kind == "icon":
            _paste_hint_icon(draw, x, y, val)
            x += _hint_icon(val).width + 4
        elif kind == "space":
            x += 9
        elif kind == "gap":
            x += 22
        elif kind == "gap2":
            x += 40
    return x


def hint_bar(draw, y, segments):
    f = F("regular", 26)
    width = layout_hint_segments(draw, segments, f, 25)
    x = (W - width) // 2
    draw_hint_segments(draw, x, y, segments, f, 25)


_KEYWORD_RECTS = None


def keyword_rects():
    """Clickable keyword bubbles in one row below the search bar, spread evenly."""
    global _KEYWORD_RECTS
    if _KEYWORD_RECTS is None:
        measure = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        f = F("bold", KEYWORD_FONT)
        widths = [max(KEYWORD_H + 2, int(measure.textlength(k, font=f)) + 36) for k in KEYWORDS]
        x0, x1 = 90, 1830
        gap = (x1 - x0 - sum(widths)) / max(1, len(widths) - 1)
        x = float(x0)
        rects = []
        for label, cw in zip(KEYWORDS, widths):
            ix = int(round(x))
            rects.append((label, ix, KEYWORD_CY - KEYWORD_H // 2,
                          ix + cw, KEYWORD_CY + KEYWORD_H // 2))
            x += cw + gap
        _KEYWORD_RECTS = rects
    return _KEYWORD_RECTS


_SIDE_VIDEO_MASK = None
_SIDE_STILLS = {}


def side_video_still(path):
    if not path:
        return None
    if path not in _SIDE_STILLS:
        img = None
        if os.path.isfile(path):
            try:
                img = Image.open(path).convert("RGB")
                img = ImageOps.fit(img, (SIDE_VIDEO_W, SIDE_VIDEO_H), method=Image.LANCZOS)
                img = img.convert("RGBA")
            except Exception:
                img = None
        _SIDE_STILLS[path] = img
    return _SIDE_STILLS[path]


def side_video_mask(w, h):
    global _SIDE_VIDEO_MASK
    if _SIDE_VIDEO_MASK is None:
        m = Image.new("L", (w, h), 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1],
                                            radius=SIDE_VIDEO_RADIUS, fill=255)
        _SIDE_VIDEO_MASK = m
    return _SIDE_VIDEO_MASK


class SideVideo:
    """Muted looping YouTube Short for one side of the search screen."""

    def __init__(self, video_id, x, y, w, h, ytdlp, ffmpeg, log, still_path=None):
        self.video_id = video_id
        self.x, self.y = x, y
        self.still_path = still_path
        self.ytdlp = ytdlp
        self.ffmpeg = ffmpeg
        self.log = log
        self.w, self.h = w, h
        self.frame_bytes = self.w * self.h * 4
        self.lock = threading.Lock()
        self.frame = None
        self.seq = 0
        self.active = True
        self.stop_event = threading.Event()
        self.proc = None
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()

    def set_active(self, active):
        self.active = bool(active)

    def latest(self):
        with self.lock:
            return self.frame, self.seq

    def stop(self):
        self.stop_event.set()
        self._kill_proc()

    def _kill_proc(self):
        proc = self.proc
        self.proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=1.0)
                except Exception:
                    proc.kill()
        except Exception:
            pass
        for stream in (proc.stdout, proc.stderr):
            try:
                if stream:
                    stream.close()
            except Exception:
                pass

    def _resolve(self):
        url = "https://www.youtube.com/shorts/" + self.video_id
        err, out = _run_ytdlp_text(
            self.ytdlp,
            ["-f", "bv*[height<=720][vcodec^=avc1]/bv*[height<=720]", "-g", url],
            timeout=45)
        if err:
            raise RuntimeError(err)
        lines = [ln.strip() for ln in (out or "").splitlines() if ln.strip()]
        if not lines:
            raise RuntimeError("no video stream")
        return lines[0]

    def _run(self):
        stream_url = None
        fails = 0
        while not self.stop_event.is_set():
            if not self.active:
                time.sleep(0.1)
                continue
            try:
                if not stream_url:
                    stream_url = self._resolve()
                self.proc = _hidden_popen(
                    [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-re", "-i", stream_url,
                     "-an", "-vf", "scale={}:{}".format(self.w, self.h), "-r", "30",
                     "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                got = 0
                while not self.stop_event.is_set():
                    if not self.active:
                        time.sleep(0.1)
                        continue
                    data = self.proc.stdout.read(self.frame_bytes)
                    if not data or len(data) < self.frame_bytes:
                        break
                    with self.lock:
                        self.frame = data
                        self.seq += 1
                    got += 1
                self._kill_proc()
                if got > 0:
                    fails = 0
                else:
                    stream_url = None
                    fails += 1
                    time.sleep(min(30.0, 2.0 ** min(fails, 4)))
            except Exception as exc:
                try:
                    self.log("vicetube: side video error: {}".format(exc))
                except Exception:
                    pass
                stream_url = None
                self._kill_proc()
                fails += 1
                time.sleep(min(60.0, 2.0 ** min(fails + 1, 5)))


def draw_spinner(draw, cx, cy, radius, t, color=ACCENT):
    start = int((t * 320) % 360)
    for i in range(3):
        a0 = start + i * 120
        draw.arc([cx - radius, cy - radius, cx + radius, cy + radius], a0, a0 + 85,
                 fill=color, width=max(6, radius // 6))


# ------------------------------------------------------------------ shared memory and audio


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateFileMappingW.restype = wintypes.HANDLE
kernel32.CreateFileMappingW.argtypes = [
    wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.LPCWSTR,
]
kernel32.OpenFileMappingW.restype = wintypes.HANDLE
kernel32.OpenFileMappingW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.MapViewOfFile.restype = ctypes.c_void_p
kernel32.MapViewOfFile.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t,
]


class TvShm:
    """The TV shared memory block made by the Arcade's FrameOut, mapped read/write."""

    def __init__(self, w, h, log):
        self.w, self.h = int(w), int(h)
        self.full_w, self.full_h = self.w, self.h
        self.full_bytes = self.w * self.h * 4
        self.frame_bytes = self.full_bytes
        self.log = log
        size = SHM_HEADER + self.frame_bytes
        mapping = kernel32.OpenFileMappingW(0x000F001F, False, SHM_NAME)
        if not mapping:
            mapping = kernel32.CreateFileMappingW(wintypes.HANDLE(-1), None, 0x04, 0, size, SHM_NAME)
        if not mapping:
            raise OSError("could not open TV shared memory")
        self.handle = mapping
        self.ptr = kernel32.MapViewOfFile(mapping, 0x000F001F, 0, 0, 0)
        if not self.ptr:
            raise OSError("could not map TV shared memory")
        magic = ctypes.c_uint32.from_address(self.ptr).value
        hw = ctypes.c_uint32.from_address(self.ptr + 4).value
        hh = ctypes.c_uint32.from_address(self.ptr + 8).value
        if magic != SHM_MAGIC:
            ctypes.memmove(self.ptr, bytes(64), 64)
        # Always use our own frame size (the Arcade's output size).
        ctypes.memmove(self.ptr, SHM_MAGIC.to_bytes(4, "little"), 4)
        ctypes.memmove(self.ptr + 4, self.w.to_bytes(4, "little"), 4)
        ctypes.memmove(self.ptr + 8, self.h.to_bytes(4, "little"), 4)
        ctypes.memmove(self.ptr + 16, (0).to_bytes(4, "little"), 4)
        ctypes.memmove(self.ptr + 20, (0).to_bytes(4, "little"), 4)
        if magic != SHM_MAGIC or hw != self.full_w or hh != self.full_h:
            self.seq = 0
            ctypes.memmove(self.ptr + 12, (0).to_bytes(4, "little"), 4)
        else:
            self.seq = ctypes.c_uint32.from_address(self.ptr + 12).value
        self._seq_lock = threading.Lock()
        self._set_local_size(self.w, self.h)

    def _set_local_size(self, w, h):
        self.w, self.h = int(w), int(h)
        self.frame_bytes = self.w * self.h * 4
        arr = (ctypes.c_ubyte * self.frame_bytes).from_address(self.ptr + SHM_HEADER)
        self.mv = memoryview(arr)
        self.view = np.ctypeslib.as_array(arr).reshape(self.h, self.w, 4)

    def _inc_seq(self):
        self.seq = (self.seq + 1) & 0xFFFFFFFF or 1
        ctypes.memmove(self.ptr + 12, self.seq.to_bytes(4, "little"), 4)

    def begin_write(self):
        ctypes.memmove(self.ptr + 20, (1).to_bytes(4, "little"), 4)

    def end_write(self):
        with self._seq_lock:
            self._inc_seq()
        ctypes.memmove(self.ptr + 20, (0).to_bytes(4, "little"), 4)

    def commit(self):
        """Tell the TV to show the current picture again (no pixels written)."""
        with self._seq_lock:
            self._inc_seq()

    def set_size(self, w, h):
        """Use part of the shared block at another 16:9 size (video playback)."""
        w, h = int(w), int(h)
        if w < 2 or h < 2 or w * h * 4 > self.full_bytes or w > self.full_w or h > self.full_h:
            w, h = self.full_w, self.full_h
        w &= ~1
        h &= ~1
        if w == self.w and h == self.h:
            return
        self.begin_write()
        try:
            ctypes.memmove(self.ptr + 4, w.to_bytes(4, "little"), 4)
            ctypes.memmove(self.ptr + 8, h.to_bytes(4, "little"), 4)
            self._set_local_size(w, h)
            with self._seq_lock:
                self._inc_seq()
        finally:
            ctypes.memmove(self.ptr + 20, (0).to_bytes(4, "little"), 4)

    def reset_size(self):
        self.set_size(self.full_w, self.full_h)

    def write_frame_bytes(self, data):
        if isinstance(data, np.ndarray):
            if data.nbytes != self.frame_bytes or not data.flags["C_CONTIGUOUS"]:
                return
            src = data.ctypes.data
        else:
            if len(data) != self.frame_bytes:
                return
            src = data
        self.begin_write()
        try:
            ctypes.memmove(self.ptr + SHM_HEADER, src, self.frame_bytes)
        finally:
            self.end_write()

    def write_image(self, img):
        if img.size != (self.w, self.h):
            img = img.resize((self.w, self.h), Image.BILINEAR)
        if img.mode != "RGBA":
            img = img.convert("RGBA")
        self.write_frame_bytes(img.tobytes())


winmm = ctypes.WinDLL("winmm", use_last_error=True)
winmm.waveOutOpen.argtypes = [
    ctypes.POINTER(wintypes.HANDLE), wintypes.UINT, ctypes.c_void_p,
    ctypes.c_size_t, ctypes.c_size_t, wintypes.DWORD,
]
winmm.waveOutPrepareHeader.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.UINT]
winmm.waveOutWrite.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.UINT]
winmm.waveOutPause.argtypes = [wintypes.HANDLE]
winmm.waveOutRestart.argtypes = [wintypes.HANDLE]
winmm.waveOutReset.argtypes = [wintypes.HANDLE]
winmm.waveOutUnprepareHeader.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.UINT]
winmm.waveOutClose.argtypes = [wintypes.HANDLE]
winmm.waveOutSetVolume.argtypes = [wintypes.HANDLE, wintypes.DWORD]
winmm.waveOutGetPosition.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.UINT]
winmm.waveOutGetPosition.restype = wintypes.UINT
TIME_SAMPLES = 0x0002


class WAVEFORMATEX(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("wFormatTag", wintypes.WORD),
        ("nChannels", wintypes.WORD),
        ("nSamplesPerSec", wintypes.DWORD),
        ("nAvgBytesPerSec", wintypes.DWORD),
        ("nBlockAlign", wintypes.WORD),
        ("wBitsPerSample", wintypes.WORD),
        ("cbSize", wintypes.WORD),
    ]


class WAVEHDR(ctypes.Structure):
    _fields_ = [
        ("lpData", ctypes.c_void_p),
        ("dwBufferLength", wintypes.DWORD),
        ("dwBytesRecorded", wintypes.DWORD),
        ("dwUser", ctypes.c_size_t),
        ("dwFlags", wintypes.DWORD),
        ("dwLoops", wintypes.DWORD),
        ("lpNext", ctypes.c_void_p),
        ("reserved", ctypes.c_size_t),
    ]


WHDR_DONE = 0x00000001


class _MMTIME_UNION(ctypes.Union):
    _fields_ = [
        ("ms", wintypes.DWORD),
        ("sample", wintypes.DWORD),
        ("cb", wintypes.DWORD),
        ("ticks", wintypes.DWORD),
        ("pad", ctypes.c_byte * 8),
    ]


class MMTIME(ctypes.Structure):
    _fields_ = [("wType", wintypes.UINT), ("u", _MMTIME_UNION)]


class WavePlayer:
    """Streams 16-bit stereo PCM to the default Windows audio device."""

    def __init__(self, log, volume=DEFAULT_VOLUME, rate=48000, chunk_ms=20, buffers=24):
        self.log = log
        self.rate = rate
        self.chunk = rate * 2 * 2 * chunk_ms // 1000
        fmt = WAVEFORMATEX(1, 2, rate, rate * 4, 4, 16, 0)
        self.hwo = wintypes.HANDLE()
        res = winmm.waveOutOpen(ctypes.byref(self.hwo), 0xFFFFFFFF, ctypes.byref(fmt), 0, 0, 0)
        if res != 0:
            raise OSError("waveOutOpen failed: {}".format(res))
        self.bufs = []
        self.hdrs = []
        for _ in range(buffers):
            buf = ctypes.create_string_buffer(self.chunk)
            hdr = WAVEHDR()
            hdr.lpData = ctypes.cast(buf, ctypes.c_void_p)
            hdr.dwBufferLength = self.chunk
            if winmm.waveOutPrepareHeader(self.hwo, ctypes.byref(hdr), ctypes.sizeof(hdr)) != 0:
                raise OSError("waveOutPrepareHeader failed")
            self.bufs.append(buf)
            self.hdrs.append(hdr)
        winmm.waveOutPause(self.hwo)
        self.started = False
        self.hold = True
        self.paused = False
        self.queued = 0
        self.lock = threading.Lock()
        self.closed = False
        self.set_volume(volume)

    def set_volume(self, percent):
        percent = max(0, min(100, int(percent)))
        v = int(round(percent / 100.0 * 65535.0))
        try:
            winmm.waveOutSetVolume(self.hwo, (v << 16) | v)
        except Exception:
            pass

    def position(self):
        """Seconds of audio actually played so far (master clock for video)."""
        with self.lock:
            if self.closed:
                return None
            mm = MMTIME()
            mm.wType = TIME_SAMPLES
            try:
                res = winmm.waveOutGetPosition(self.hwo, ctypes.byref(mm), ctypes.sizeof(mm))
            except Exception:
                return None
            if res != 0 or mm.wType != TIME_SAMPLES:
                return None
            return mm.u.sample / float(self.rate)

    def _free_slot(self):
        for i, hdr in enumerate(self.hdrs):
            if not (hdr.dwFlags & 0x10) or (hdr.dwFlags & WHDR_DONE):
                return i
        return None

    def write(self, data, stop_event):
        with self.lock:
            if self.closed:
                return
        while not stop_event.is_set():
            with self.lock:
                if self.closed:
                    return
                slot = self._free_slot()
            if slot is not None:
                break
            time.sleep(0.004)
        else:
            return
        with self.lock:
            if self.closed:
                return
            buf = self.bufs[slot]
            hdr = self.hdrs[slot]
            ctypes.memmove(buf, data, len(data))
            hdr.dwBufferLength = len(data)
            hdr.dwFlags &= ~WHDR_DONE
            r = winmm.waveOutWrite(self.hwo, ctypes.byref(hdr), ctypes.sizeof(hdr))
            if r != 0:
                return
            self.queued += 1
            if not self.started and self.queued >= 6 and not self.hold:
                self.started = True
                if not self.paused:
                    winmm.waveOutRestart(self.hwo)

    def allow_start(self):
        """Let audio start once the video has its first frame ready."""
        with self.lock:
            self.hold = False
            if self.closed or self.started:
                return
            if self.queued >= 6 and not self.paused:
                self.started = True
                try:
                    winmm.waveOutRestart(self.hwo)
                except Exception:
                    pass

    def pause(self):
        self.paused = True
        with self.lock:
            if not self.closed:
                try:
                    winmm.waveOutPause(self.hwo)
                except Exception:
                    pass

    def resume(self):
        self.paused = False
        with self.lock:
            if not self.closed and (self.started or self.queued >= 6):
                self.started = True
                try:
                    winmm.waveOutRestart(self.hwo)
                except Exception:
                    pass

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            try:
                winmm.waveOutReset(self.hwo)
            except Exception:
                pass
            for hdr in self.hdrs:
                try:
                    winmm.waveOutUnprepareHeader(self.hwo, ctypes.byref(hdr), ctypes.sizeof(hdr))
                except Exception:
                    pass
            try:
                winmm.waveOutClose(self.hwo)
            except Exception:
                pass


def blend_overlay(view, overlay):
    """Blend a bottom-strip RGBA overlay (bar_h, w, 4) into the RGBA TV picture."""
    bh = overlay.shape[0]
    if bh <= 0 or bh > view.shape[0] or overlay.shape[1] != view.shape[1]:
        return
    region = view[view.shape[0] - bh:, :, :]
    a = overlay[:, :, 3:4].astype(np.uint16)
    reg = region[:, :, :3].astype(np.uint16)
    ov = overlay[:, :, :3].astype(np.uint16)
    region[:, :, :3] = ((reg * (255 - a) + ov * a) // 255).astype(np.uint8)
    region[:, :, 3] = 255


# ------------------------------------------------------------------ ViceTube lookups


def _run_ytdlp_json(ytdlp, args, timeout=90):
    err, out = _run_ytdlp_text(ytdlp, args, timeout=timeout)
    if err:
        raise RuntimeError(err)
    return json.loads(out)


def search_youtube(ytdlp, query, count=MAX_RESULTS, log=None):
    data = _run_ytdlp_json(
        ytdlp, ["--flat-playlist", "-J", "ytsearch{}:{}".format(int(count), query)], timeout=60)
    entries = data.get("entries") or []
    results = []
    for e in entries:
        if not isinstance(e, dict):
            continue
        vid = str(e.get("id") or "").strip()
        if not vid or vid.startswith("http"):
            continue
        results.append({
            "id": vid,
            "title": str(e.get("title") or "ViceTube video"),
            "channel": str(e.get("channel") or e.get("uploader") or ""),
            "duration": float(e.get("duration") or 0),
        })
    return results


def fetch_popular_videos(ytdlp, search_url, count, log=None, label="popular videos",
                         min_duration=60.0):
    """Fetch a YouTube search URL with a time filter and rank videos by views."""
    data = _run_ytdlp_json(ytdlp, ["--flat-playlist", "-J", search_url], timeout=60)
    entries = [e for e in (data.get("entries") or []) if isinstance(e, dict)]

    def pick(min_dur, skip=()):
        out = []
        seen = set(skip)
        for e in entries:
            vid = str(e.get("id") or "").strip()
            if not vid or vid.startswith("http") or vid in seen:
                continue
            dur = float(e.get("duration") or 0)
            live = str(e.get("live_status") or "")
            if dur < min_dur or dur > 4 * 3600:
                continue
            if live in ("is_live", "is_upcoming", "post_live"):
                continue
            seen.add(vid)
            out.append({
                "id": vid,
                "title": str(e.get("title") or "ViceTube video"),
                "channel": str(e.get("channel") or e.get("uploader") or ""),
                "duration": dur,
                "views": int(e.get("view_count") or 0),
            })
        out.sort(key=lambda r: r["views"], reverse=True)
        return out

    picks = pick(min_duration)
    if len(picks) < count:
        extra = pick(0.0, skip={p["id"] for p in picks})
        picks = sorted(picks + extra, key=lambda r: r["views"], reverse=True)
    picks = picks[:count]
    for p in picks:
        p.pop("views", None)
    if not picks:
        raise RuntimeError("no {} found".format(label))
    if log:
        log("ViceTube {}: {} videos ({})".format(
            label, len(picks), ", ".join(p["id"] for p in picks[:6])))
    return picks


def fetch_daily_previews(ytdlp, count=PREVIEW_COUNT, log=None):
    """Top "GTA 6" videos uploaded today: YouTube's Today filter, ranked by views."""
    return fetch_popular_videos(ytdlp, PREVIEW_SEARCH_URL, count, log=log,
                                label="daily previews")


def fetch_vodka_day(ytdlp, count=PREVIEW_COUNT, log=None):
    """Most popular "Vodka GTA 6" videos uploaded today, ranked by views."""
    return fetch_popular_videos(ytdlp, VODKA_DAY_URL, count, log=log,
                                label="Vodka GTA 6 today")


def fetch_vodka_week(ytdlp, count=MAX_SEARCH_RESULTS, log=None):
    """Most popular "Vodka GTA 6" videos from this week, ranked by views."""
    return fetch_popular_videos(ytdlp, VODKA_WEEK_URL, count, log=log,
                                label="Vodka GTA 6 this week")


def is_vodka_query(q):
    q = str(q or "").strip().casefold()
    return q == "vodka" or q == VODKA_QUERY.casefold()


def compose_previews(gta_items=None, vodka_items=None):
    """Build the 6 bottom cards: fixed left, 4 GTA 6 previews, Vodka GTA 6 right."""
    items = [dict(FIXED_LEFT_PREVIEW)]
    used = {FIXED_LEFT_PREVIEW["id"]}
    right = None
    for it in (vodka_items or []):
        vid = str((it or {}).get("id") or "")
        if vid and vid not in used:
            right = dict(it)
            used.add(vid)
            break
    if right is None:
        right = dict(VODKA_FALLBACK_PREVIEW)
        used.add(right["id"])
    pool = list(gta_items or []) + list(FALLBACK_PREVIEWS) + [VODKA_FALLBACK_PREVIEW]
    for it in pool:
        if len(items) >= PREVIEW_COUNT - 1:
            break
        vid = str((it or {}).get("id") or "")
        if not vid or vid in used:
            continue
        used.add(vid)
        items.append(dict(it))
    items.append(right)
    while len(items) < PREVIEW_COUNT:
        items.append(dict(FIXED_LEFT_PREVIEW))
    return items[:PREVIEW_COUNT]


def load_preview_cache():
    try:
        with open(PREVIEWS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if data.get("version") != PREVIEW_CACHE_VERSION:
            return "", []
        items = [it for it in (data.get("items") or [])
                 if isinstance(it, dict) and it.get("id") and it.get("title")]
        if (len(items) >= PREVIEW_COUNT
                and items[0].get("id") == FIXED_LEFT_PREVIEW["id"]):
            return str(data.get("date") or ""), items[:PREVIEW_COUNT]
    except Exception:
        pass
    return "", []


def save_preview_cache(items, date_str):
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        tmp = PREVIEWS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": PREVIEW_CACHE_VERSION, "date": date_str,
                       "items": items}, f)
        os.replace(tmp, PREVIEWS_FILE)
    except Exception:
        pass


def resolve_stream(ytdlp, video_id, log=None, fallback=False, sixty=False):
    url = "https://www.youtube.com/watch?v=" + video_id
    if fallback:
        selector = FALLBACK_FORMAT_SELECTOR
    else:
        selector = FORMAT_SELECTOR_60 if sixty else FORMAT_SELECTOR
    data = _run_ytdlp_json(ytdlp, ["-f", selector, "-J", url], timeout=90)
    video_url = audio_url = None
    fps = 0.0
    width = height = 0
    req = data.get("requested_formats") or data.get("requested_formats_downloader") or []
    if req:
        for f in req:
            v = str(f.get("vcodec") or "none")
            a = str(f.get("acodec") or "none")
            if v != "none" and not video_url:
                video_url = f.get("url")
                fps = float(f.get("fps") or 0)
                width = int(f.get("width") or 0)
                height = int(f.get("height") or 0)
            if a != "none" and not audio_url:
                audio_url = f.get("url")
    if not video_url:
        video_url = data.get("url")
    if not audio_url:
        audio_url = data.get("url")
    if not video_url:
        raise RuntimeError("no playable video stream was found")
    if not audio_url:
        audio_url = video_url
    if fps <= 0:
        fps = float(data.get("fps") or 0)
    if fps <= 0:
        fps = 30.0
    if width <= 0:
        width = int(data.get("width") or 0)
    if height <= 0:
        height = int(data.get("height") or 0)
    return {
        "title": str(data.get("title") or ""),
        "duration": float(data.get("duration") or 0),
        "is_live": bool(data.get("is_live")),
        "fps": fps,
        "width": width,
        "height": height,
        "video_url": video_url,
        "audio_url": audio_url,
        "headers": data.get("http_headers") or {},
    }


def thumbnail_path(video_id):
    return os.path.join(CACHE_DIR, "thumb-{}.jpg".format(video_id))


# ------------------------------------------------------------------ direct player


class DirectPlayer:
    """Runs ffmpeg video + audio and writes frames straight to the TV picture."""

    def __init__(self, writer, ffmpeg, log, volume=DEFAULT_VOLUME):
        self.writer = writer
        self.ffmpeg = ffmpeg
        self.log = log
        self.volume = volume
        self.video_proc = None
        self.audio_proc = None
        self.video_thread = None
        self.audio_thread = None
        self.audio = None
        self.stop_event = threading.Event()
        self.ended = threading.Event()
        self.frame_lock = threading.Lock()
        self.overlay_rgba = None
        self.paused = False
        self.start_offset = 0.0
        self.play_t0 = 0.0
        self.paused_at = None
        self.paused_total = 0.0
        self.frames = 0
        self.error = None
        self.duration = 0.0
        self.is_live = False
        self.started = False
        self.fps = 30.0
        self.max_fps = 30.0
        self.audio_eof = False
        self.resync_request = None
        self.last_commit = 0.0
        self.stage = None
        self.cursor = None

    def start(self, info, start=0.0, max_fps=30.0):
        self.info = info
        self.duration = float(info.get("duration") or 0)
        self.is_live = bool(info.get("is_live"))
        src_fps = float(info.get("fps") or 30.0)
        if src_fps <= 0:
            src_fps = 30.0
        # 30 fps mode shows up to 30 new pictures per second. 60 fps mode (true fullscreen
        # only) shows up to 60. Play slower sources at their own rate, and thin faster ones.
        self.max_fps = 60.0 if float(max_fps or 30.0) >= 60.0 else 30.0
        self.fps = max(1.0, min(self.max_fps, src_fps))
        self.audio_eof = False
        self.resync_request = None
        self.start_offset = max(0.0, float(start))
        # Keep native video resolution when it fits the TV (1080p or 1440p); this saves a
        # costly upscale and makes the picture sharper when the source is already 1440p.
        full_w, full_h = self.writer.full_w, self.writer.full_h
        src_w = int(info.get("width") or 0)
        src_h = int(info.get("height") or 0)
        if src_w > 0 and src_h > 0:
            fit_h = min(full_h, src_h, max(1, src_w * 9 // 16))
            out_h = max(360, (int(fit_h) // 2) * 2)
            out_w = int(round(out_h * 16.0 / 9.0 / 2.0)) * 2
            if out_w > full_w:
                out_w = full_w
                out_h = (int(round(out_w * 9.0 / 16.0 / 2.0)) * 2)
            out_h = min(full_h, max(2, out_h))
            out_w = min(full_w, max(2, out_w))
        else:
            out_w, out_h = full_w, full_h
        # Keep the loading screen at full size until the first video frame is ready.
        self.out_w, self.out_h = out_w, out_h
        w, h = out_w, out_h
        fps_filter = "fps={:d},".format(int(self.max_fps)) if src_fps > self.max_fps + 0.5 else ""
        same_size = (src_w == w and src_h == h)
        if same_size:
            vf = fps_filter.rstrip(",")
            if not vf:
                vf = "null"
        else:
            vf = (fps_filter + "scale={w}:{h}:force_original_aspect_ratio=decrease:flags=bicubic,"
                  "pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black").format(w=w, h=h)
        self.stage = np.empty(w * h * 4, dtype=np.uint8)
        headers = info.get("headers") or {}
        ua = str(headers.get("User-Agent") or USER_AGENT)
        header_lines = []
        for hk, hv in headers.items():
            if str(hk).lower() in ("user-agent", "referer"):
                continue
            header_lines.append("{}: {}\r\n".format(hk, hv))
        header_arg = ["-headers", "".join(header_lines)] if header_lines else []
        seek_args = []
        if self.start_offset > 0.5 and not self.is_live:
            seek_args = ["-ss", "{:.3f}".format(self.start_offset)]
        video_cmd = [
            self.ffmpeg, "-hide_banner", "-loglevel", "error",
        ] + seek_args + ["-user_agent", ua, "-referer", "https://www.youtube.com/",
                         "-reconnect", "1", "-reconnect_streamed", "1",
                         "-reconnect_delay_max", "5"] + header_arg + [
                         "-i", info["video_url"],
                         "-an", "-vf", vf, "-pix_fmt", "rgba", "-f", "rawvideo", "pipe:1"]
        audio_cmd = [
            self.ffmpeg, "-hide_banner", "-loglevel", "error",
        ] + seek_args + ["-user_agent", ua, "-referer", "https://www.youtube.com/",
                         "-reconnect", "1", "-reconnect_streamed", "1",
                         "-reconnect_delay_max", "5"] + header_arg + [
                         "-i", info["audio_url"],
                         "-vn", "-f", "s16le", "-ac", "2", "-ar", "48000", "pipe:1"]
        self.video_proc = _hidden_popen(video_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.audio_proc = _hidden_popen(audio_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.video_err = []
        self.audio_err = []
        threading.Thread(target=self._drain_stderr, args=(self.video_proc, self.video_err), daemon=True).start()
        threading.Thread(target=self._drain_stderr, args=(self.audio_proc, self.audio_err), daemon=True).start()
        self.audio = WavePlayer(self.log, self.volume)
        self.last_commit = 0.0
        self.play_t0 = time.monotonic()
        self.paused_total = 0.0
        self.paused_at = None
        self.paused = False
        self.frames = 0
        self.error = None
        self.cursor = None
        self.stop_event.clear()
        self.ended.clear()
        self.video_thread = threading.Thread(target=self._video_loop, daemon=True)
        self.audio_thread = threading.Thread(target=self._audio_loop, daemon=True)
        self.started = True
        self.video_thread.start()
        self.audio_thread.start()

    def playback_time(self):
        """Playback position in seconds: audio device clock first, wall clock fallback."""
        if self.audio is not None and self.audio.started and not self.audio.closed:
            pos = self.audio.position()
            if pos is not None:
                return pos
        if self.paused_at is not None:
            now = self.paused_at
        else:
            now = time.monotonic()
        return max(0.0, now - self.play_t0 - self.paused_total)

    def _video_loop(self):
        stage = self.stage
        mv = memoryview(stage)
        total = len(mv)
        fps = self.fps if self.fps > 0 else 30.0
        try:
            frame_idx = 0
            waited_audio = False
            while not self.stop_event.is_set():
                if self.paused:
                    time.sleep(0.008)
                    continue
                got = 0
                ok = True
                while got < total:
                    r = self.video_proc.stdout.readinto(mv[got:])
                    if not r:
                        ok = False
                        break
                    got += r
                if not ok:
                    break
                if not waited_audio:
                    # The first frame is ready: let the sound start now, so both begin together.
                    waited_audio = True
                    if self.audio is not None:
                        self.audio.allow_start()
                    while not self.stop_event.is_set():
                        if self.audio is None or self.audio.closed or self.audio.started or self.audio_eof:
                            break
                        time.sleep(0.004)
                due = frame_idx / fps
                # Pace video by the audio device clock. If decoding falls behind,
                # skip frames to stay in step with the sound.
                discard = False
                last_clock = -1.0
                last_progress = time.monotonic()
                while not self.stop_event.is_set():
                    if self.paused:
                        discard = True
                        while self.paused and not self.stop_event.is_set():
                            time.sleep(0.008)
                        last_clock = -1.0
                        last_progress = time.monotonic()
                        continue
                    clock = self.playback_time()
                    wait = due - clock
                    if wait <= 0.002:
                        break
                    if clock > last_clock + 0.0005:
                        last_clock = clock
                        last_progress = time.monotonic()
                    elif self.audio_eof and time.monotonic() - last_progress > 0.30:
                        # Audio finished just before the last video frame: do not hang.
                        break
                    time.sleep(min(0.005, max(0.001, wait)))
                if self.stop_event.is_set():
                    break
                if discard:
                    # The pending frame was shown as the paused picture with the controls.
                    frame_idx += 1
                    continue
                lag = self.playback_time() - due
                if lag > 1.5:
                    # The decoder cannot keep up at all: restart at the current picture time.
                    self.resync_request = self.progress()
                    break
                if lag > 0.20:
                    frame_idx += 1
                    continue
                committed = True
                with self.frame_lock:
                    if self.stop_event.is_set():
                        break
                    if self.paused:
                        committed = False
                    else:
                        if (self.writer.w, self.writer.h) != (self.out_w, self.out_h):
                            self.writer.set_size(self.out_w, self.out_h)
                        self.writer.begin_write()
                        try:
                            ctypes.memmove(self.writer.ptr + SHM_HEADER, stage.ctypes.data, total)
                            ov = self.overlay_rgba
                            if ov is not None:
                                try:
                                    blend_overlay(self.writer.view, ov)
                                except Exception:
                                    pass
                            if self.cursor is not None:
                                try:
                                    blend_cursor(self.writer.view, self.cursor)
                                except Exception:
                                    pass
                        finally:
                            self.writer.end_write()
                        self.last_commit = time.monotonic()
                        self.frames += 1
                if not committed:
                    while self.paused and not self.stop_event.is_set():
                        time.sleep(0.008)
                    frame_idx += 1
                    continue
                frame_idx += 1
        except Exception as exc:
            self.error = str(exc)
            self.log("ViceTube video error: {}".format(exc))
        finally:
            self.ended.set()

    def _audio_loop(self):
        try:
            while not self.stop_event.is_set():
                data = self.audio_proc.stdout.read(self.audio.chunk)
                if not data:
                    break
                if len(data) < self.audio.chunk:
                    data += bytes(self.audio.chunk - len(data))
                self.audio.write(data, self.stop_event)
        except Exception as exc:
            self.log("ViceTube audio error: {}".format(exc))
        finally:
            self.audio_eof = True

    def progress(self):
        if not self.started:
            return self.start_offset
        pos = self.start_offset + self.playback_time()
        if self.duration > 0:
            pos = min(pos, self.duration)
        return max(0.0, pos)

    def toggle_pause(self):
        if not self.started or self.ended.is_set():
            return False
        if not self.paused:
            self.paused = True
            self.paused_at = time.monotonic()
            if self.audio:
                self.audio.pause()
        else:
            now = time.monotonic()
            if self.paused_at is not None:
                self.paused_total += now - self.paused_at
            self.paused_at = None
            self.paused = False
            if self.audio:
                self.audio.resume()
        return self.paused

    def set_volume(self, percent):
        self.volume = max(0, min(100, int(percent)))
        if self.audio:
            self.audio.set_volume(self.volume)

    def stop(self):
        self.stop_event.set()
        if self.audio:
            try:
                self.audio.close()
            except Exception:
                pass
        _kill_proc(self.video_proc)
        _kill_proc(self.audio_proc)
        for t in (self.video_thread, self.audio_thread):
            if t is not None and t.is_alive():
                t.join(timeout=1.5)
        self.video_proc = None
        self.audio_proc = None
        self.started = False
        self.overlay_rgba = None

    def _drain_stderr(self, proc, sink):
        try:
            data = proc.stderr.read() if proc is not None and proc.stderr is not None else b""
            if data:
                sink.append(data.decode("utf-8", "ignore"))
        except Exception:
            pass

    def stderr_text(self):
        try:
            return ("".join(self.video_err) + "".join(self.audio_err))[-400:]
        except Exception:
            return ""


# ------------------------------------------------------------------ input


class XINPUT_GAMEPAD(ctypes.Structure):
    _fields_ = [
        ("wButtons", wintypes.WORD),
        ("bLeftTrigger", ctypes.c_ubyte),
        ("bRightTrigger", ctypes.c_ubyte),
        ("sThumbLX", ctypes.c_short),
        ("sThumbLY", ctypes.c_short),
        ("sThumbRX", ctypes.c_short),
        ("sThumbRY", ctypes.c_short),
    ]


class XINPUT_STATE(ctypes.Structure):
    _fields_ = [("dwPacketNumber", wintypes.DWORD), ("Gamepad", XINPUT_GAMEPAD)]


_CURSOR_SPRITE = None
_CURSOR_SPRITES_VIDEO = {}
_SIDE_OUT_MASK = {}


def mouse_cursor_sprite():
    """The ViceTube mouse pointer arrow (UI pixels)."""
    global _CURSOR_SPRITE
    if _CURSOR_SPRITE is None:
        img = Image.new("RGBA", (32, 44), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        pts = [(2, 2), (2, 35), (11, 27), (17, 41), (23, 38), (17, 25), (28, 24)]
        d.polygon(pts, fill=(255, 255, 255, 255))
        d.line(pts + [pts[0]], fill=(20, 16, 40, 255), width=3)
        _CURSOR_SPRITE = img
    return _CURSOR_SPRITE


def blend_cursor(view, pos, screen_w=W, screen_h=H):
    """Draw the ViceTube mouse pointer over a TV video frame (view: RGBA array)."""
    vh, vw = view.shape[:2]
    key = (vw, vh)
    sprite = _CURSOR_SPRITES_VIDEO.get(key)
    if sprite is None:
        scale = max(1.0, vw / float(screen_w))
        sc = mouse_cursor_sprite()
        size = (max(1, int(sc.width * scale)), max(1, int(sc.height * scale)))
        sprite = np.asarray(sc.resize(size, Image.NEAREST), dtype=np.uint8)
        _CURSOR_SPRITES_VIDEO[key] = sprite
    px = int(pos[0] * vw / float(screen_w))
    py = int(pos[1] * vh / float(screen_h))
    sh, sw = sprite.shape[:2]
    x0, y0 = max(0, px), max(0, py)
    x1, y1 = min(vw, px + sw), min(vh, py + sh)
    if x1 <= x0 or y1 <= y0:
        return None
    sub = sprite[y0 - py:y1 - py, x0 - px:x1 - px]
    alpha = sub[:, :, 3:4].astype(np.uint16)
    if not alpha.any():
        return None
    region = view[y0:y1, x0:x1, :3].astype(np.uint16)
    rgb = sub[:, :, :3].astype(np.uint16)
    view[y0:y1, x0:x1, :3] = ((region * (255 - alpha) + rgb * alpha) // 255).astype(np.uint8)
    return (x0, y0, x1, y1)


class RealInput:
    """Controller, physical keyboard and mouse.

    The mouse is read with Windows raw input (relative movement and buttons) so it still
    works when the game hides or locks the Windows pointer (raw mouse aiming). A virtual
    pointer in UI space is moved by those deltas; when raw input is not available the
    normal Windows pointer position is used.
    """

    KEYMAP = {
        0x25: "left", 0x26: "up", 0x27: "right", 0x28: "down",
        0x0D: "enter", 0x1B: "escape", 0x08: "backspace", 0x20: "space",
        0xBD: "-", 0xBE: ".", 0xBC: ",",
    }

    def __init__(self, log):
        self.log = log
        self._xinput = None
        try:
            self._xinput = ctypes.WinDLL("xinput1_4.dll")
        except OSError:
            try:
                self._xinput = ctypes.WinDLL("xinput9_1_0.dll")
            except OSError:
                self._xinput = None
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        self._user32.GetAsyncKeyState.restype = ctypes.c_short
        self._user32.GetForegroundWindow.restype = wintypes.HWND
        self._user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self._user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        self._k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self._k32.OpenProcess.restype = wintypes.HANDLE
        self._k32.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        self._k32.QueryFullProcessImageNameW.restype = wintypes.BOOL
        self._k32.CloseHandle.argtypes = [wintypes.HANDLE]
        self._k32.CloseHandle.restype = wintypes.BOOL
        self._fg_ok = True
        self._fg_checked = 0.0
        self._game_exes = ("vodka.exe", "larp.exe")
        self._vk = {}
        for vk, name in self.KEYMAP.items():
            self._vk[vk] = name
        for c in range(65, 91):
            self._vk[c] = chr(c)
        for d in range(48, 58):
            self._vk[d] = chr(d)
        self.prev_down = {vk: False for vk in self._vk}
        self.cand_buttons = 0
        self.cand_since = time.monotonic()
        self.buttons = 0
        self.prev_mouse = False
        self.prev_mouse_pos = None
        self.cursor_x = W / 2.0
        self.cursor_y = H / 2.0
        self._raw_ok = False
        self._raw_hwnd = None
        self._raw_dx = 0
        self._raw_dy = 0
        self._raw_abs = None
        self._raw_buttons = 0
        self._raw_left = False
        self._click_latch = False
        self._back_latch = False
        self.prev_back_down = False
        self.back_pressed = False
        self.mouse_speed = _mouse_speed()
        self._raw_setup()

    def _raw_setup(self):
        """Register raw mouse input on a hidden window so deltas arrive while the game runs."""
        try:
            user32 = self._user32
            class WNDCLASSEXW(ctypes.Structure):
                _fields_ = [
                    ("cbSize", wintypes.UINT),
                    ("style", wintypes.UINT),
                    ("lpfnWndProc", ctypes.c_void_p),
                    ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int),
                    ("hInstance", wintypes.HINSTANCE),
                    ("hIcon", wintypes.HICON),
                    ("hCursor", wintypes.HANDLE),
                    ("hbrBackground", wintypes.HBRUSH),
                    ("lpszMenuName", wintypes.LPCWSTR),
                    ("lpszClassName", wintypes.LPCWSTR),
                    ("hIconSm", wintypes.HICON),
                ]
            class RAWINPUTDEVICE(ctypes.Structure):
                _fields_ = [
                    ("usUsagePage", wintypes.USHORT),
                    ("usUsage", wintypes.USHORT),
                    ("dwFlags", wintypes.DWORD),
                    ("hwndTarget", wintypes.HWND),
                ]
            class RAWINPUTHEADER(ctypes.Structure):
                _fields_ = [
                    ("dwType", wintypes.DWORD),
                    ("dwSize", wintypes.DWORD),
                    ("hDevice", wintypes.HANDLE),
                    ("wParam", wintypes.WPARAM),
                ]
            class RAWMOUSE(ctypes.Structure):
                # Windows layout: usFlags (2 bytes), 2 bytes padding, then the
                # ulButtons union (low word = button flags, high word = data).
                _fields_ = [
                    ("usFlags", wintypes.USHORT),
                    ("ulButtons", wintypes.DWORD),
                    ("ulRawButtons", wintypes.DWORD),
                    ("lLastX", wintypes.LONG),
                    ("lLastY", wintypes.LONG),
                    ("ulExtraInformation", wintypes.DWORD),
                ]
            class MSG(ctypes.Structure):
                _fields_ = [
                    ("hwnd", wintypes.HWND),
                    ("message", wintypes.UINT),
                    ("wParam", wintypes.WPARAM),
                    ("lParam", wintypes.LPARAM),
                    ("time", wintypes.DWORD),
                    ("pt", wintypes.POINT),
                ]
            self._RAWINPUTHEADER = RAWINPUTHEADER
            self._RAWMOUSE = RAWMOUSE
            self._MSG = MSG
            WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
                                         wintypes.WPARAM, wintypes.LPARAM)
            user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            user32.DefWindowProcW.restype = ctypes.c_ssize_t

            def wndproc(hwnd, msg, wp, lp):
                return user32.DefWindowProcW(hwnd, msg, wp, lp)

            self._wndproc = WNDPROC(wndproc)
            user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
            user32.RegisterClassExW.restype = wintypes.ATOM
            user32.CreateWindowExW.argtypes = [
                wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
            ]
            user32.CreateWindowExW.restype = wintypes.HWND
            user32.RegisterRawInputDevices.argtypes = [
                ctypes.POINTER(RAWINPUTDEVICE), wintypes.UINT, wintypes.UINT]
            user32.RegisterRawInputDevices.restype = wintypes.BOOL
            user32.GetRawInputData.argtypes = [
                wintypes.HANDLE, wintypes.UINT, ctypes.c_void_p,
                ctypes.POINTER(wintypes.UINT), wintypes.UINT]
            user32.GetRawInputData.restype = wintypes.UINT
            user32.PeekMessageW.argtypes = [
                ctypes.POINTER(MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
            user32.PeekMessageW.restype = wintypes.BOOL
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
            k32.GetModuleHandleW.restype = wintypes.HMODULE
            hinst = k32.GetModuleHandleW(None)
            cls = "JasonViceTubeRawInput"
            wc = WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
            wc.lpfnWndProc = ctypes.cast(self._wndproc, ctypes.c_void_p).value
            wc.hInstance = hinst
            wc.lpszClassName = cls
            user32.RegisterClassExW(ctypes.byref(wc))  # fine when the class already exists
            hwnd = user32.CreateWindowExW(0, cls, "ViceTubeInput", 0, 0, 0, 0, 0,
                                          None, None, hinst, None)
            if not hwnd:
                return
            self._raw_hwnd = hwnd
            rid = RAWINPUTDEVICE(0x01, 0x02, 0x00000100, hwnd)  # mouse, RIDEV_INPUTSINK
            if not user32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(RAWINPUTDEVICE)):
                return
            self._raw_ok = True
            # Start the virtual pointer where the Windows pointer is now.
            pt = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            sw = user32.GetSystemMetrics(0) or W
            sh = user32.GetSystemMetrics(1) or H
            self.cursor_x = min(max(0.0, pt.x * W / float(max(1, sw))), W - 1.0)
            self.cursor_y = min(max(0.0, pt.y * H / float(max(1, sh))), H - 1.0)
        except Exception:
            self._raw_ok = False

    def _raw_move(self, dx, dy):
        if dx or dy:
            self._raw_dx += int(dx)
            self._raw_dy += int(dy)

    def _pump_raw(self):
        if not self._raw_ok or not self._raw_hwnd:
            return
        msg = self._MSG()
        while self._user32.PeekMessageW(ctypes.byref(msg), self._raw_hwnd, 0, 0, 1):
            if msg.message == 0x00FF:  # WM_INPUT
                self._read_raw_input(msg.lParam)

    def _read_raw_input(self, hrawinput):
        size = wintypes.UINT(0)
        hdr_size = ctypes.sizeof(self._RAWINPUTHEADER)
        self._user32.GetRawInputData(hrawinput, 0x10000003, None, ctypes.byref(size), hdr_size)
        if size.value == 0 or size.value > 256:
            return
        buf = (ctypes.c_ubyte * size.value)()
        got = self._user32.GetRawInputData(hrawinput, 0x10000003, buf, ctypes.byref(size), hdr_size)
        mouse_size = ctypes.sizeof(self._RAWMOUSE)
        if got == 0xFFFFFFFF or got < hdr_size + mouse_size:
            return
        self._parse_raw_mouse(bytes(buf[hdr_size:hdr_size + mouse_size]))

    def _parse_raw_mouse(self, raw):
        rm = self._RAWMOUSE.from_buffer_copy(raw)
        if rm.usFlags & 0x01:  # absolute device (tablet / remote desktop)
            self._raw_abs = (rm.lLastX, rm.lLastY)
        else:
            self._raw_move(rm.lLastX, rm.lLastY)
        self._raw_buttons |= (rm.ulButtons & 0xFFFF)

    def _down(self, vk):
        return bool(self._user32.GetAsyncKeyState(vk) & 0x8000)

    def foreground_ok(self):
        """True only while the game window (or this program) is in front."""
        now = time.monotonic()
        if now - self._fg_checked < 0.04:
            return self._fg_ok
        self._fg_checked = now
        ok = False
        try:
            hwnd = self._user32.GetForegroundWindow()
            if hwnd:
                pid = wintypes.DWORD()
                self._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value == os.getpid():
                    ok = True
                elif pid.value:
                    handle = self._k32.OpenProcess(0x1000, False, pid.value)
                    if handle:
                        try:
                            buf = ctypes.create_unicode_buffer(1024)
                            size = wintypes.DWORD(1024)
                            if self._k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                                ok = os.path.basename(buf.value).lower() in self._game_exes
                        finally:
                            self._k32.CloseHandle(handle)
        except Exception:
            ok = False
        self._fg_ok = ok
        return ok

    def pad(self):
        if self._xinput is None:
            return None
        for i in range(4):
            st = XINPUT_STATE()
            try:
                if self._xinput.XInputGetState(i, ctypes.byref(st)) == 0:
                    g = st.Gamepad
                    raw = int(g.wButtons)
                    now = time.monotonic()
                    if raw != self.cand_buttons:
                        self.cand_buttons = raw
                        self.cand_since = now
                    elif now - self.cand_since >= 0.020:
                        self.buttons = self.cand_buttons
                    g.wButtons = self.buttons
                    return g
            except Exception:
                pass
        return None

    def keys(self):
        new = set()
        if not self.foreground_ok():
            return new
        for vk, name in self._vk.items():
            down = self._down(vk)
            if down and not self.prev_down[vk]:
                new.add(name)
            self.prev_down[vk] = down
        return new

    def mouse(self):
        self.back_pressed = False
        try:
            self._pump_raw()
            fg = self.foreground_ok()
            if self._raw_ok:
                dx, dy = self._raw_dx, self._raw_dy
                self._raw_dx = self._raw_dy = 0
                ab = self._raw_abs
                self._raw_abs = None
                btns = self._raw_buttons
                self._raw_buttons = 0
                if btns & 0x0001:
                    self._raw_left = True
                    self._click_latch = True
                if btns & 0x0002:
                    self._raw_left = False
                if btns & 0x0040:  # side button 4 (the usual mouse Back button)
                    self._back_latch = True
                down = self._raw_left
                if not fg:
                    self._click_latch = False
                    self._back_latch = False
                    self.prev_mouse = down
                    return int(self.cursor_x), int(self.cursor_y), False, False
                moved = False
                if ab is not None:
                    self.cursor_x = min(max(0.0, ab[0] * W / 65535.0), W - 1.0)
                    self.cursor_y = min(max(0.0, ab[1] * H / 65535.0), H - 1.0)
                    moved = True
                elif dx or dy:
                    sw = self._user32.GetSystemMetrics(0) or W
                    sh = self._user32.GetSystemMetrics(1) or H
                    self.cursor_x = min(max(0.0, self.cursor_x + dx * self.mouse_speed * W / float(max(1, sw))), W - 1.0)
                    self.cursor_y = min(max(0.0, self.cursor_y + dy * self.mouse_speed * H / float(max(1, sh))), H - 1.0)
                    moved = True
                clicked = self._click_latch or (down and not self.prev_mouse)
                self._click_latch = False
                self.back_pressed = self._back_latch
                self._back_latch = False
                self.prev_mouse = down
                return int(self.cursor_x), int(self.cursor_y), clicked, moved
            # Fallback: the normal Windows pointer (when raw input is not available).
            pt = wintypes.POINT()
            self._user32.GetCursorPos(ctypes.byref(pt))
            back_down = bool(self._user32.GetAsyncKeyState(0x05) & 0x8000)  # VK_XBUTTON1
            if not fg:
                self.prev_mouse = False
                self.prev_back_down = back_down
                self.prev_mouse_pos = (pt.x, pt.y)
                return 0, 0, False, False
            sw = self._user32.GetSystemMetrics(0) or 1920
            sh = self._user32.GetSystemMetrics(1) or 1080
            x = int(pt.x * W / max(1, sw))
            y = int(pt.y * H / max(1, sh))
            self.cursor_x, self.cursor_y = float(x), float(y)
            down = bool(self._user32.GetAsyncKeyState(0x01) & 0x8000)
            clicked = down and not self.prev_mouse
            self.back_pressed = back_down and not self.prev_back_down
            self.prev_back_down = back_down
            moved = self.prev_mouse_pos is None or (abs(pt.x - self.prev_mouse_pos[0]) + abs(pt.y - self.prev_mouse_pos[1])) > 2
            self.prev_mouse = down
            self.prev_mouse_pos = (pt.x, pt.y)
            return x, y, clicked, moved
        except Exception:
            return int(self.cursor_x), int(self.cursor_y), False, False

    def drain(self):
        """Forget queued raw input and button state after the mouse was not in use."""
        try:
            self._pump_raw()
        except Exception:
            pass
        self._raw_dx = 0
        self._raw_dy = 0
        self._raw_abs = None
        self._raw_buttons = 0
        self._raw_left = False
        self._click_latch = False
        self._back_latch = False
        self.back_pressed = False
        self.prev_mouse = False
        self.prev_back_down = False
        self.prev_mouse_pos = None


# ------------------------------------------------------------------ virtual keyboard layout


def kb_layout():
    """Keys in 1920x1080 UI space: list of rows, each a list of key dicts."""
    rows = [
        [("1", "1"), ("2", "2"), ("3", "3"), ("4", "4"), ("5", "5"),
         ("6", "6"), ("7", "7"), ("8", "8"), ("9", "9"), ("0", "0")],
        [("Q", "Q"), ("W", "W"), ("E", "E"), ("R", "R"), ("T", "T"), ("Y", "Y"),
         ("U", "U"), ("I", "I"), ("O", "O"), ("P", "P")],
        [("A", "A"), ("S", "S"), ("D", "D"), ("F", "F"), ("G", "G"), ("H", "H"),
         ("J", "J"), ("K", "K"), ("L", "L")],
        [("Z", "Z"), ("X", "X"), ("C", "C"), ("V", "V"), ("B", "B"), ("N", "N"),
         ("M", "M"), ("-", "-"), (".", ".")],
        [("SPACE", "Space", 250), ("BACK", "Back", 140), ("CLEAR", "Clear", 140),
         ("SEARCH", "Search", 180), ("CLOSE", "Close", 140)],
    ]
    key_h, gap, y0 = 66, 13, 301
    scale = 1.265  # 15% bigger, then 10% bigger again
    layout = []
    for r, row in enumerate(rows):
        entries = []
        for item in row:
            if len(item) == 3:
                entries.append((item[0], item[1], int(round(item[2] * scale))))
            else:
                entries.append((item[0], item[1], int(round(76 * scale))))
        total = sum(e[2] for e in entries) + gap * (len(entries) - 1)
        x = (W - total) // 2
        row_keys = []
        for kid, label, kw in entries:
            row_keys.append({
                "id": kid, "label": label, "x": x, "y": y0 + r * (key_h + gap),
                "w": kw, "h": key_h,
            })
            x += kw + gap
        layout.append(row_keys)
    return layout


KB_LAYOUT = kb_layout()


# ------------------------------------------------------------------ the app


class YoutubeApp:
    def __init__(self, out, log, keyboard_mouse=False, arcade_vk=0x76, key_down=None,
                 touch_marker=None, should_exit=None, input_source=None, fullscreen=None):
        self.out = out
        self.log = log
        self.keyboard_mouse = keyboard_mouse
        self.fullscreen = fullscreen
        self.arcade_vk = int(arcade_vk or 0x76)
        self.key_down = key_down or (lambda vk: False)
        self.touch_marker = touch_marker or (lambda: None)
        self.should_exit = should_exit or (lambda: False)
        tools = youtube_tools(log)
        if not tools:
            raise RuntimeError("ViceTube tools (yt-dlp and ffmpeg) were not found")
        self.ytdlp, self.ffmpeg = tools
        self.shm = TvShm(out.w, out.h, log)
        self.w, self.h = self.shm.w, self.shm.h
        self.input = input_source or RealInput(log)
        self.bg = background()
        self.keys = KB_LAYOUT
        self.state = "search"
        self.query = ""
        self.kb_visible = False
        self.kb_cursor = [1, 0]
        self.kb_focus = "kb"
        self.keyword_sel = 0
        self.preview_sel = 0
        self.preview_thumbs = {}
        self.preview_started = 0
        preview_date, preview_items = load_preview_cache()
        self.previews_date = preview_date
        self.previews = preview_items or compose_previews()
        self.play_origin = "results"
        self._last_alive_commit = 0.0
        self.kb_last_input = time.monotonic()
        self.results = []
        self.results_sel = 0
        self.results_scroll = 0
        self.search_busy = False
        self.search_token = 0
        self.search_error = ""
        self.search_append = False
        self.vodka_mode = False
        self.no_more_results = False
        self.current_title = ""
        self.resolve_result = None
        self.resolve_token = 0
        self.play_token = 0
        self.player = None
        self.info = None
        self.message = ""
        self.message_until = 0.0
        self.volume = DEFAULT_VOLUME
        self.play_retries = 0
        self.current_item = None
        self.scrub_dir = 0
        self.scrub_next = 0.0
        self.rstick_vol_dir = 0
        self.rstick_vol_next = 0.0
        self.overlay_until = 0.0
        self.overlay_rendered_at = 0.0
        self._overlay_rgba = None
        self.overlay_visible = False
        self.prev_buttons = 0
        self.stick_latch = False
        self.prev_hotkey = self.key_down(self.arcade_vk)
        self.prev_fps60_key = False
        self.prev_fullscreen_key = False
        self.fps60 = False
        self.play_mode = 30
        self._pending_sixty = False
        self._pending_resume = None
        self.combo_since = None
        self.back_since = None
        self.mouse_ui = (0, 0)
        self.mouse_moved_ui = False
        self.mouse_seen_at = 0.0
        self._cursor_drawn = False
        self._cursor_state = None
        self._ui_base_img = None
        self._out_base = None
        self._out_frame = None
        self._out_cursor_box = None
        self._out_side_boxes = []
        self._ui_dirty = True
        self._ui_bytes = None
        self._last_commit = 0.0
        self._last_anim = 0.0
        self._last_ui_img = None
        self._last_blink = None
        self.side_videos = []
        self.thumbs = {}
        self.thumb_version = 0
        self.thumb_started = 0
        self.stop = False
        self.finished = False
        self._last_marker = 0.0
        self._last_status = 0.0
        self._resolve_info_text = ""

    # -------------------------------------------------------------- helpers

    def log_msg(self, msg):
        try:
            self.log("vicetube: " + msg)
        except Exception:
            pass

    def push_frame(self, force=False):
        now = time.monotonic()
        animating = self.search_busy or (self.state == "loading") or self.state == "searching"
        side = (self.state == "search"
                and any(v.seq > 0 for v in self.side_videos))
        blink = (int(now * 2) % 2) if self.kb_visible else -1
        cursor_shown = self.mouse_cursor_shown(now)
        cursor_state = (int(self.mouse_ui[0]), int(self.mouse_ui[1]), cursor_shown)
        out_ok = (self._out_base is not None and self._out_frame is not None
                  and self._out_base.shape[0] == self.h and self._out_base.shape[1] == self.w)
        # While the side video plays, only its picture changes: reuse the last full UI render
        # and paste the newest video frame over the output picture.
        fast = (side and out_ok and not force and not self._ui_dirty and not animating
                and blink == self._last_blink
                and now - self._last_anim >= SIDE_VIDEO_INTERVAL)
        # Moving the mouse only redraws the pointer over the last UI picture.
        cursor_only = (not fast and not side and not force and not self._ui_dirty
                       and not animating and out_ok
                       and self._cursor_state != cursor_state)
        need_render = (force or self._ui_dirty
                       or (animating and now - self._last_anim >= 0.16)
                       or (side and now - self._last_anim >= SIDE_VIDEO_INTERVAL))
        if fast:
            frame = self._out_frame
            self._restore_out_regions()
            self._out_side_boxes = self._paste_side_video_out(frame)
            self._out_cursor_box = blend_cursor(frame, self.mouse_ui) if cursor_shown else None
            self._cursor_state = cursor_state
            self._cursor_drawn = cursor_shown
            self._write_out_frame(frame, now)
        elif cursor_only:
            frame = self._out_frame
            if self._out_cursor_box is not None:
                x0, y0, x1, y1 = self._out_cursor_box
                frame[y0:y1, x0:x1] = self._out_base[y0:y1, x0:x1]
                self._out_cursor_box = None
            self._out_cursor_box = blend_cursor(frame, self.mouse_ui) if cursor_shown else None
            self._cursor_state = cursor_state
            self._cursor_drawn = cursor_shown
            self._write_out_frame(frame, now)
        elif need_render:
            img = self.render_ui(now)
            self._out_base = self._to_out_array(self._ui_base_img)
            frame = self._out_base.copy()
            self._out_frame = frame
            self._out_side_boxes = []
            self._out_cursor_box = blend_cursor(frame, self.mouse_ui) if cursor_shown else None
            self._last_blink = blink
            self._write_out_frame(frame, now)
        elif self._out_frame is not None and now - self._last_commit >= 0.45:
            # Keep the TV picture alive while nothing changes.
            self.shm.write_frame_bytes(self._out_frame)
            self._last_commit = now

    def _write_ui(self, img, now):
        if img.size != (self.w, self.h):
            if img.mode != "RGBA":
                img = img.convert("RGBA")
            data = None
            if cv2 is not None:
                try:
                    data = cv2.resize(np.asarray(img), (self.w, self.h),
                                      interpolation=cv2.INTER_LINEAR).tobytes()
                except Exception:
                    data = None
            if data is None:
                img = img.resize((self.w, self.h), Image.BILINEAR)
                data = img.tobytes()
        else:
            if img.mode != "RGBA":
                img = img.convert("RGBA")
            data = img.tobytes()
        self._ui_bytes = data
        self._ui_dirty = False
        self._last_anim = now
        self.shm.write_frame_bytes(self._ui_bytes)
        self._last_commit = now

    def _side_outline(self, d, index, sv):
        x, y, w, h = sv.x, sv.y, sv.w, sv.h
        if self.focused_side() == index:
            d.rounded_rectangle([x - 3, y - 3, x + w + 2, y + h + 2],
                                radius=SIDE_VIDEO_RADIUS + 3, outline=(255, 45, 170, 255), width=3)
        else:
            d.rounded_rectangle([x, y, x + w - 1, y + h - 1],
                                radius=SIDE_VIDEO_RADIUS, outline=(120, 104, 190, 150), width=2)

    def _to_out_array(self, img):
        """The UI image at the TV shared-memory size, as a writable RGBA numpy array."""
        if img.size != (self.w, self.h):
            if img.mode != "RGBA":
                img = img.convert("RGBA")
            if cv2 is not None:
                try:
                    arr = cv2.resize(np.asarray(img), (self.w, self.h),
                                     interpolation=cv2.INTER_LINEAR)
                    return np.ascontiguousarray(arr)
                except Exception:
                    pass
            img = img.resize((self.w, self.h), Image.BILINEAR)
        elif img.mode != "RGBA":
            img = img.convert("RGBA")
        return np.array(img, dtype=np.uint8)

    def _write_out_frame(self, frame, now):
        self._ui_bytes = None
        self._ui_dirty = False
        self._last_anim = now
        self.shm.write_frame_bytes(frame)
        self._last_commit = now

    def _restore_out_regions(self):
        """Put the base picture back under the pointer and side video boxes."""
        frame = self._out_frame
        base = self._out_base
        if self._out_cursor_box is not None:
            x0, y0, x1, y1 = self._out_cursor_box
            frame[y0:y1, x0:x1] = base[y0:y1, x0:x1]
            self._out_cursor_box = None
        for box in self._out_side_boxes:
            x0, y0, x1, y1 = box
            frame[y0:y1, x0:x1] = base[y0:y1, x0:x1]
        self._out_side_boxes = []

    def _paste_side_video_out(self, arr):
        """Paste the side video frames into an output-size RGBA array. Returns the boxes used."""
        vh, vw = arr.shape[:2]
        boxes = []
        for sv in self.side_videos:
            data, _seq = sv.latest()
            if data is None:
                continue
            try:
                frame = Image.frombuffer("RGBA", (sv.w, sv.h), data, "raw", "RGBA", 0, 1)
            except Exception:
                continue
            ox = int(round(sv.x * vw / float(W)))
            oy = int(round(sv.y * vh / float(H)))
            sw = max(1, int(round(sv.w * vw / float(W))))
            sh = max(1, int(round(sv.h * vh / float(H))))
            if ox >= vw or oy >= vh:
                continue
            sw = min(sw, vw - ox)
            sh = min(sh, vh - oy)
            key = (sv.w, sv.h, sw, sh)
            mask = _SIDE_OUT_MASK.get(key)
            if mask is None:
                mask = side_video_mask(sv.w, sv.h).resize((sw, sh), Image.BILINEAR)
                _SIDE_OUT_MASK[key] = mask
            if cv2 is not None:
                try:
                    f = np.frombuffer(data, np.uint8).reshape(sv.h, sv.w, 4)
                    f = cv2.resize(f, (sw, sh), interpolation=cv2.INTER_LINEAR)
                    frame = Image.fromarray(f, "RGBA")
                except Exception:
                    frame = frame.resize((sw, sh), Image.BILINEAR)
            else:
                frame = frame.resize((sw, sh), Image.BILINEAR)
            region = np.ascontiguousarray(arr[oy:oy + sh, ox:ox + sw])
            view = Image.frombuffer("RGBA", (sw, sh), region, "raw", "RGBA", 0, 1)
            view.paste(frame, (0, 0), mask)
            arr[oy:oy + sh, ox:ox + sw] = np.asarray(view)
            boxes.append((ox, oy, ox + sw, oy + sh))
        return boxes

    def _paste_side_video(self, img):
        d = None
        for i, sv in enumerate(self.side_videos):
            data, _seq = sv.latest()
            if data is None:
                continue
            try:
                frame = Image.frombuffer("RGBA", (sv.w, sv.h), data, "raw", "RGBA", 0, 1)
            except Exception:
                continue
            img.paste(frame, (sv.x, sv.y), side_video_mask(sv.w, sv.h))
            if d is None:
                d = ImageDraw.Draw(img)
            self._side_outline(d, i, sv)

    def set_state(self, state):
        self.state = state
        self._ui_dirty = True
        for sv in self.side_videos:
            sv.set_active(state == "search")

    def hide_keyboard(self):
        if self.kb_visible:
            self.kb_visible = False
            self._ui_dirty = True

    def show_keyboard(self):
        self.kb_visible = True
        self.kb_focus = "kb"
        self.kb_last_input = time.monotonic()
        self._ui_dirty = True

    def focus_keyboard(self):
        self.kb_focus = "kb"
        self.kb_last_input = time.monotonic()
        self._ui_dirty = True

    def focus_previews(self, index=None):
        if index is not None and self.previews:
            self.preview_sel = max(0, min(len(self.previews) - 1, index))
        self.kb_focus = "previews"
        self.kb_last_input = time.monotonic()
        self._ui_dirty = True

    def focus_side(self, index):
        if not (0 <= index < len(self.side_videos)):
            return False
        self.kb_focus = "side_left" if index == 0 else "side_right"
        self.kb_last_input = time.monotonic()
        self._ui_dirty = True
        return True

    def focused_side(self):
        if self.kb_focus == "side_left":
            return 0
        if self.kb_focus == "side_right":
            return 1
        return None

    def focus_keywords(self, now=None):
        self.kb_focus = "keywords"
        self.keyword_sel = max(0, min(len(KEYWORDS) - 1, self.keyword_sel))
        self.kb_last_input = now if now is not None else time.monotonic()
        self._ui_dirty = True

    def move_keyword(self, delta):
        if not KEYWORDS:
            return
        sel = max(0, min(len(KEYWORDS) - 1, self.keyword_sel + delta))
        self.keyword_sel = sel
        self.kb_last_input = time.monotonic()
        self._ui_dirty = True

    def activate_keyword(self):
        if not KEYWORDS:
            return
        label = KEYWORDS[max(0, min(len(KEYWORDS) - 1, self.keyword_sel))]
        self.query = label
        self.start_search()

    def mouse_cursor_shown(self, now):
        return self.mouse_seen_at > 0.0 and (now - self.mouse_seen_at) <= CURSOR_IDLE_SECONDS

    def _draw_mouse_cursor(self, img):
        cur = mouse_cursor_sprite()
        x = int(min(max(0.0, self.mouse_ui[0]), W - cur.width))
        y = int(min(max(0.0, self.mouse_ui[1]), H - cur.height))
        img.alpha_composite(cur, (x, y))

    def set_message(self, text, seconds=4.0):
        self.message = text or ""
        self.message_until = time.monotonic() + seconds
        self._ui_dirty = True

    # -------------------------------------------------------------- search

    def start_search(self, query=None):
        if query is not None:
            self.query = query
        q = self.query.strip()
        if not q:
            self.set_message("Type something to search")
            return
        self.kb_visible = False
        self.search_busy = True
        self.search_append = False
        self.no_more_results = False
        self.search_error = ""
        self.search_token += 1
        token = self.search_token
        vodka = is_vodka_query(q)
        self.vodka_mode = vodka
        self.set_state("searching")
        if vodka:
            self.log_msg("searching '{}' (popular today, then this week)".format(VODKA_QUERY))
        else:
            self.log_msg("searching '{}'".format(q))

        def work():
            try:
                if vodka:
                    res = fetch_vodka_day(self.ytdlp, VODKA_DAY_RESULTS, self.log)
                else:
                    res = search_youtube(self.ytdlp, q, MAX_RESULTS, self.log)
                self._search_done = (token, res, None, False)
            except Exception as exc:
                self._search_done = (token, None, str(exc), False)

        self._search_done = None
        threading.Thread(target=work, daemon=True).start()

    def load_more_results(self):
        """Fetch more results in the background when the user nears the end."""
        if self.search_busy or self.no_more_results or self.state != "results":
            return
        if len(self.results) >= MAX_SEARCH_RESULTS:
            self.no_more_results = True
            return
        q = self.query.strip()
        if not q:
            return
        if getattr(self, "vodka_mode", False) and is_vodka_query(q):
            self.search_busy = True
            self.search_append = True
            self.search_error = ""
            self.search_token += 1
            token = self.search_token
            self.log_msg("loading this week's popular '{}' results".format(VODKA_QUERY))

            def work_week():
                try:
                    res = fetch_vodka_week(self.ytdlp, MAX_SEARCH_RESULTS, self.log)
                    self._search_done = (token, res, None, True)
                except Exception as exc:
                    self._search_done = (token, None, str(exc), True)

            self._search_done = None
            threading.Thread(target=work_week, daemon=True).start()
            return
        want = min(len(self.results) + SEARCH_BATCH, MAX_SEARCH_RESULTS)
        self.search_busy = True
        self.search_append = True
        self.search_error = ""
        self.search_token += 1
        token = self.search_token
        self.log_msg("loading more results ({} -> {})".format(len(self.results), want))

        def work():
            try:
                res = search_youtube(self.ytdlp, q, want, self.log)
                self._search_done = (token, res, None, True)
            except Exception as exc:
                self._search_done = (token, None, str(exc), True)

        self._search_done = None
        threading.Thread(target=work, daemon=True).start()

    def poll_search(self):
        done = getattr(self, "_search_done", None)
        if not done:
            return
        self._search_done = None
        token, res, err, append = done
        if token != self.search_token:
            return
        self.search_busy = False
        if err:
            self.search_error = err
            if append:
                self.set_message("Could not load more results: {}".format(err))
                return
            self.set_message("Search failed: {}".format(err))
            self.results = []
            self.set_state("results")
            return
        if append:
            known = {r["id"] for r in self.results}
            added = 0
            for r in (res or []):
                if r["id"] in known:
                    continue
                known.add(r["id"])
                self.results.append(r)
                added += 1
            if added == 0:
                self.no_more_results = True
            self.log_msg("more results: +{} total={}".format(added, len(self.results)))
            if added:
                self.start_thumbnails()
            self._ui_dirty = True
            return
        self.results = res or []
        self.results_sel = 0
        self.results_scroll = 0
        self.set_state("results")
        self.log_msg("search results: {} ({})".format(len(self.results), self.query))
        if self.results:
            self.start_thumbnails()
        else:
            self.set_message("No results found")

    # -------------------------------------------------------------- thumbnails

    def start_thumbnails(self):
        try:
            os.makedirs(CACHE_DIR, exist_ok=True)
        except Exception:
            pass
        ids = [r["id"] for r in self.results if r["id"] not in self.thumbs]
        if not ids:
            return
        self.thumb_started += 1
        token = self.thumb_started
        self._thumb_token = token

        def work():
            for vid in ids:
                if self._thumb_token != token or self.stop:
                    return
                path = thumbnail_path(vid)
                if not os.path.isfile(path):
                    try:
                        try:
                            os.makedirs(CACHE_DIR, exist_ok=True)
                        except Exception:
                            pass
                        req = urllib.request.Request(
                            "https://i.ytimg.com/vi/{}/mqdefault.jpg".format(vid),
                            headers={"User-Agent": USER_AGENT})
                        with urllib.request.urlopen(req, timeout=15) as r:
                            data = r.read(1024 * 1024)
                        with open(path + ".tmp", "wb") as f:
                            f.write(data)
                        os.replace(path + ".tmp", path)
                    except Exception:
                        continue
                try:
                    img = Image.open(path).convert("RGB")
                    self.thumbs[vid] = img
                    self._ui_dirty = True
                except Exception:
                    continue

        threading.Thread(target=work, daemon=True).start()

    def thumb_for(self, vid):
        img = self.thumbs.get(vid)
        if img is not None:
            return img
        path = thumbnail_path(vid)
        if os.path.isfile(path):
            try:
                img = Image.open(path).convert("RGB")
                self.thumbs[vid] = img
                return img
            except Exception:
                pass
        return None

    def preview_thumb_path(self, vid):
        return os.path.join(CACHE_DIR, "preview-{}.jpg".format(vid))

    def refresh_daily_previews(self):
        """Update bottom previews once per day: fixed left, GTA 6 middle, top Vodka right."""
        today = time.strftime("%Y-%m-%d")
        if self.previews_date == today and len(self.previews) >= PREVIEW_COUNT:
            return

        def work():
            gta_items, vodka_items, errors = [], [], []
            try:
                gta_items = fetch_daily_previews(self.ytdlp, PREVIEW_COUNT + 2, self.log)
            except Exception as exc:
                errors.append("GTA 6: {}".format(exc))
            try:
                vodka_items = fetch_vodka_day(self.ytdlp, 2, self.log)
            except Exception as exc:
                errors.append("Vodka GTA 6: {}".format(exc))
            if self.stop:
                return
            if not gta_items and not vodka_items:
                self.log_msg("daily previews failed: " + "; ".join(errors))
                return
            if errors:
                self.log_msg("daily previews partial: " + "; ".join(errors))
            items = compose_previews(gta_items, vodka_items)
            self.previews = items
            if gta_items and vodka_items:
                self.previews_date = today
                save_preview_cache(items, today)
            if self.preview_sel >= len(self.previews):
                self.preview_sel = 0
            self.start_preview_thumbnails()
            self._ui_dirty = True

        threading.Thread(target=work, daemon=True).start()

    def start_preview_thumbnails(self):
        try:
            os.makedirs(CACHE_DIR, exist_ok=True)
        except Exception:
            pass
        self.preview_started += 1
        token = self.preview_started
        items = list(self.previews)
        keep = {it["id"] for it in items}
        self.preview_thumbs = {k: v for k, v in self.preview_thumbs.items() if k in keep}
        # Delete thumbnail files for preview videos that are no longer shown.
        try:
            for name in os.listdir(CACHE_DIR):
                if name.startswith("preview-") and name.endswith(".jpg"):
                    vid = name[len("preview-"):-len(".jpg")]
                    if vid not in keep:
                        try:
                            os.remove(os.path.join(CACHE_DIR, name))
                        except Exception:
                            pass
        except Exception:
            pass

        def work():
            for item in items:
                vid = item["id"]
                if self.stop or self.preview_started != token:
                    return
                path = self.preview_thumb_path(vid)
                if not os.path.isfile(path):
                    data = None
                    for name in ("maxresdefault.jpg", "hq720.jpg", "sddefault.jpg", "hqdefault.jpg"):
                        try:
                            req = urllib.request.Request(
                                "https://i.ytimg.com/vi/{}/{}".format(vid, name),
                                headers={"User-Agent": USER_AGENT})
                            with urllib.request.urlopen(req, timeout=12) as r:
                                data = r.read(2 * 1024 * 1024)
                            if data:
                                break
                        except Exception:
                            data = None
                    if not data:
                        continue
                    try:
                        with open(path + ".tmp", "wb") as f:
                            f.write(data)
                        os.replace(path + ".tmp", path)
                    except Exception:
                        continue
                try:
                    img = Image.open(path).convert("RGB")
                    img = ImageOps.fit(img, (640, 360), method=Image.LANCZOS)
                    self.preview_thumbs[vid] = img
                    self._ui_dirty = True
                except Exception:
                    continue

        threading.Thread(target=work, daemon=True).start()

    def preview_thumb_for(self, vid):
        img = self.preview_thumbs.get(vid)
        if img is not None:
            return img
        path = self.preview_thumb_path(vid)
        if os.path.isfile(path):
            try:
                img = Image.open(path).convert("RGB")
                self.preview_thumbs[vid] = img
                return img
            except Exception:
                pass
        return None

    # -------------------------------------------------------------- playback

    def _resolve_item(self, result, fallback=False, sixty=None, resume=None):
        self.current_item = dict(result)
        self.current_title = result.get("title") or ""
        self.resolve_token += 1
        token = self.resolve_token
        self.resolve_result = None
        self._pending_sixty = self.fps60_active() if sixty is None else bool(sixty)
        self._pending_resume = resume or (0.0, False)
        self._resolve_info_text = self.current_title
        self.set_state("loading")
        self.log_msg("resolving {}{}{}".format(result["id"], " (fallback format)" if fallback else "",
                                              " (60 fps stream)" if self._pending_sixty else ""))
        vid = result["id"]
        sixty_flag = self._pending_sixty

        def work():
            try:
                info = resolve_stream(self.ytdlp, vid, self.log, fallback=fallback, sixty=sixty_flag)
                self.resolve_result = (token, info, None)
            except Exception as exc:
                self.resolve_result = (token, None, str(exc))

        threading.Thread(target=work, daemon=True).start()

    def play_result(self, index):
        if not self.results or not (0 <= index < len(self.results)):
            return
        self.play_origin = "results"
        self.results_sel = index
        self.play_retries = 0
        self._ensure_visible()
        self._resolve_item(self.results[index])

    def play_preview(self, index):
        if not (0 <= index < len(self.previews)):
            return
        self.play_origin = "search"
        self.preview_sel = index
        self.kb_visible = False
        self.play_retries = 0
        self._resolve_item(self.previews[index])

    def play_side(self, index):
        if not (0 <= index < len(self.side_videos)):
            return False
        sv = self.side_videos[index]
        self.play_origin = "search"
        self.kb_visible = False
        self.play_retries = 0
        self._resolve_item({"id": sv.video_id, "title": "YouTube Short", "channel": "", "duration": 0})
        return True

    def return_from_play(self, message=""):
        if self.play_origin == "search":
            self.set_state("search")
            self.show_keyboard()
        else:
            self.set_state("results")
        if message:
            self.set_message(message)

    def fps60_active(self):
        """True when 60 fps mode is on and true fullscreen is active."""
        if not self.fps60 or self.fullscreen is None:
            return False
        try:
            return bool(self.fullscreen.is_active())
        except Exception:
            return False

    def fullscreen_active(self):
        if self.fullscreen is None:
            return False
        try:
            return bool(self.fullscreen.is_active())
        except Exception:
            return False

    def toggle_fullscreen(self):
        if self.fullscreen is None:
            return
        active = self.fullscreen.toggle()
        self.log_msg("fullscreen {}".format("on" if active else "off"))
        self._ui_dirty = True
        if self.overlay_visible or (self.player is not None and self.player.paused):
            self._redraw_overlay(force=True)

    def toggle_fps60(self):
        self.fps60 = not self.fps60
        active = self.fps60_active()
        self.log_msg("60 fps mode {} (fullscreen only, {})".format(
            "on" if self.fps60 else "off", "active" if active else "inactive"))
        self.set_message("60 fps mode {} (fullscreen only)".format("ON" if self.fps60 else "OFF"))
        if self.state == "playing":
            self.show_overlay()
            self._redraw_overlay(force=True)

    def restart_for_mode(self, want_mode, player):
        """Switch between 30 and 60 fps playback at the current picture position."""
        pos = player.progress() if player is not None else 0.0
        paused = bool(player.paused) if player is not None else False
        if player is not None and player.duration > 0:
            pos = min(pos, max(0.0, player.duration - 1.5))
        pos = max(0.0, pos)
        self.log_msg("switch to {} fps at {:.1f}s{}".format(
            want_mode, pos, " (paused)" if paused else ""))
        if want_mode == 60 and self.info is not None and float(self.info.get("fps") or 0) < 50:
            # The current stream is 30 fps: resolve a 60 fps stream, then resume here.
            item = self.current_item or {}
            if item.get("id"):
                self._resolve_item(item, sixty=True, resume=(pos, paused))
                self.push_frame(force=True)
                return
        if self.info is not None:
            self.start_streams(self.info, pos, sixty=(want_mode == 60))
            if paused and self.player is not None:
                self.toggle_pause()
                self.overlay_visible = True
                self._redraw_overlay(force=True)

    def start_streams(self, info, start=0.0, sixty=None):
        if sixty is None:
            sixty = self.fps60_active()
        if self.player is not None:
            self.player.stop()
            self.player = None
        self.info = info
        self.play_mode = 60 if sixty else 30
        self.player = DirectPlayer(self.shm, self.ffmpeg, self.log, self.volume)
        self.player.set_volume(self.volume)
        self.player.start(info, start, max_fps=60.0 if sixty else 30.0)
        self.overlay_visible = False
        self._overlay_rgba = None
        self.overlay_until = 0.0
        self.overlay_rendered_at = 0.0
        self.combo_since = None
        self.back_since = None
        self.set_state("playing")
        self.log_msg("playing '{}' start={:.1f} mode={}fps source={:.0f}fps".format(
            info.get("title") or self.current_title, start, self.play_mode,
            float(info.get("fps") or 0)))

    def poll_resolve(self):
        res = self.resolve_result
        if not res:
            return
        self.resolve_result = None
        token, info, err = res
        if token != self.resolve_token:
            return
        if err or not info:
            self._pending_resume = None
            self.log_msg("resolve failed: {}".format(err))
            self.return_from_play("Could not play video: {}".format(err or "unknown error"))
            self._ui_dirty = True
            return
        self.info = info
        if info.get("title"):
            self.current_title = info["title"]
        pos, paused = self._pending_resume or (0.0, False)
        self._pending_resume = None
        self.start_streams(info, pos)
        if paused and self.player is not None:
            self.toggle_pause()
            self.overlay_visible = True
            self._redraw_overlay(force=True)

    def stop_playback(self, go_results=True, message=""):
        if self.player is not None:
            try:
                self.player.stop()
            except Exception:
                pass
            self.player = None
        self.info = None
        self._pending_resume = None
        self.overlay_visible = False
        self._overlay_rgba = None
        self.resolve_token += 1
        self.combo_since = None
        self.back_since = None
        self.scrub_dir = 0
        self.scrub_next = 0.0
        self.rstick_vol_dir = 0
        self.shm.reset_size()
        if go_results:
            self.return_from_play(message)
        self._ui_dirty = True

    def toggle_pause(self):
        if self.player is None:
            return
        paused = self.player.toggle_pause()
        if paused:
            self.overlay_visible = True
            self.overlay_until = 0.0
            self.overlay_rendered_at = 0.0
            self._redraw_overlay(force=True)
        else:
            # Unpause: clear the controls bar at once.
            self.overlay_visible = False
            self.overlay_until = 0.0
            self.overlay_rendered_at = 0.0
            self._overlay_rgba = None
            if self.player is not None:
                self.player.overlay_rgba = None

    def show_overlay(self, seconds=OVERLAY_SECONDS, paused=False):
        self.overlay_until = max(self.overlay_until, time.monotonic() + seconds)
        self.overlay_visible = True
        self.overlay_rendered_at = 0.0

    def adjust_volume(self, delta):
        if self.player is None:
            return
        self.volume = max(0, min(100, self.volume + delta))
        self.player.set_volume(self.volume)
        self.show_overlay()
        self._redraw_overlay(force=True)

    def seek_to(self, pos):
        if self.player is None or self.info is None:
            return
        if self.player.is_live:
            return
        duration = float(self.info.get("duration") or 0)
        if duration <= 0:
            return
        pos = max(0.0, min(pos, max(0.0, duration - 1.5)))
        was_paused = self.player.paused
        info = self.info
        self.log_msg("seek {:.1f}s".format(pos))
        self.start_streams(info, pos)
        if was_paused and self.player is not None:
            self.player.toggle_pause()
            self.overlay_visible = True
            self.overlay_rendered_at = 0.0
            self._redraw_overlay(force=True)
        else:
            self.show_overlay(OVERLAY_SECONDS)
            self._redraw_overlay(force=True)

    def _overlay_pil(self):
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rectangle([0, 910, W, H], fill=(4, 3, 10, 195))
        d.line([0, 910, W, 910], fill=(205, 195, 255, 90), width=2)
        paused = bool(self.player is not None and self.player.paused)
        # buttons
        d.rounded_rectangle([90, 938, 210, 998], radius=28, fill=(238, 238, 246, 255))
        d.text((150, 967), "Back", font=F("bold", 26), fill=(20, 20, 30, 255), anchor="mm")
        d.rounded_rectangle([230, 938, 390, 998], radius=28, fill=(238, 238, 246, 255))
        if paused:
            cx, cy = 268, 968
            d.polygon([(cx - 10, cy - 15), (cx + 11, cy), (cx - 10, cy + 15)], fill=(20, 20, 30, 255))
            label = "Play"
        else:
            cx, cy = 268, 968
            d.rectangle([cx - 10, cy - 15, cx - 2, cy + 15], fill=(20, 20, 30, 255))
            d.rectangle([cx + 4, cy - 15, cx + 12, cy + 15], fill=(20, 20, 30, 255))
            label = "Pause"
        d.text((376, 968), label, font=F("bold", 24), fill=(20, 20, 30, 255), anchor="rm")
        # time
        pos = self.player.progress() if self.player is not None else 0
        dur = float((self.info or {}).get("duration") or (self.player.duration if self.player else 0))
        if dur > 0:
            time_text = "{} / {}".format(format_time(pos), format_time(dur))
        else:
            time_text = format_time(pos)
        d.text((420, 968), time_text, font=F("bold", 28), fill=WHITE, anchor="lm")
        # progress track
        tx0, tx1, ty = 680, 1800, 968
        d.rounded_rectangle([tx0, ty - 5, tx1, ty + 5], radius=5, fill=(255, 255, 255, 60))
        if dur > 0:
            frac = max(0.0, min(1.0, pos / dur))
        else:
            frac = 0.0
        kx = tx0 + int((tx1 - tx0) * frac)
        if kx > tx0:
            d.rounded_rectangle([tx0, ty - 5, kx, ty + 5], radius=5, fill=ACCENT)
        d.ellipse([kx - 13, ty - 13, kx + 13, ty + 13], fill=(245, 242, 255, 255))
        # title + volume
        title = fit_text(d, self.current_title or (self.info or {}).get("title") or "ViceTube",
                         F("bold", 30), 620)
        d.text((230, 1035), title, font=F("bold", 30), fill=TEXT, anchor="lm")
        hf = F("regular", 23)
        draw_hint_segments(d, 900, 1035, fullscreen_hints(self.fullscreen_active(), self.fps60),
                           hf, 24, SUB)
        d.text((1810, 1035), "Vol {}%".format(self.volume), font=F("regular", 26),
               fill=SUB, anchor="rm")
        return img

    def _redraw_overlay(self, force=False):
        if self.player is None:
            return
        now = time.monotonic()
        if not force and now - self.overlay_rendered_at < 0.25:
            return
        self.overlay_rendered_at = now
        img = self._overlay_pil()
        cur_w, cur_h = self.shm.w, self.shm.h
        y0 = int(round(910.0 * cur_h / float(H)))
        bar_h = cur_h - y0
        bar = img.crop((0, 910, W, H)).resize((cur_w, max(1, bar_h)), Image.BILINEAR)
        ov = np.asarray(bar, dtype=np.uint8)
        self._overlay_rgba = ov
        if self.player.paused:
            # Draw straight into the paused frame.
            if self.player.frame_lock.acquire(timeout=0.05):
                try:
                    self.shm.begin_write()
                    try:
                        blend_overlay(self.shm.view, ov)
                        if self.mouse_cursor_shown(time.monotonic()):
                            blend_cursor(self.shm.view, self.mouse_ui)
                    finally:
                        self.shm.end_write()
                    self.player.last_commit = time.monotonic()
                finally:
                    self.player.frame_lock.release()
        else:
            self.player.overlay_rgba = ov

    def hide_overlay(self):
        self.overlay_visible = False
        self._overlay_rgba = None
        if self.player is not None and not self.player.paused:
            self.player.overlay_rgba = None

    # -------------------------------------------------------------- input on UI pages

    def kb_key_at(self, x, y):
        for r, row in enumerate(self.keys):
            for c, k in enumerate(row):
                if k["x"] <= x <= k["x"] + k["w"] and k["y"] <= y <= k["y"] + k["h"]:
                    return r, c, k
        return None

    def result_row_at(self, x, y):
        if not (150 <= x <= 1770):
            return None
        for i in range(len(self.results)):
            idx = self.results_scroll + i
            if idx >= len(self.results):
                break
            ry = RESULTS_Y + i * (ROW_H + ROW_GAP)
            if ry <= y <= ry + ROW_H:
                return idx
        return None

    def keyword_at(self, x, y):
        for label, x0, y0, x1, y1 in keyword_rects():
            if x0 <= x <= x1 and y0 <= y <= y1:
                return label
        return None

    def side_index_at(self, x, y):
        for i, sv in enumerate(self.side_videos):
            if sv.x <= x <= sv.x + sv.w and sv.y <= y <= sv.y + sv.h:
                return i
        return None

    def preview_at(self, x, y):
        n = len(self.previews)
        if n <= 0:
            return None
        total = n * PREVIEW_W + (n - 1) * PREVIEW_GAP
        x0 = (W - total) // 2
        if not (PREVIEW_Y - 12 <= y <= PREVIEW_Y + PREVIEW_CARD_H + 12):
            return None
        for i in range(n):
            px = x0 + i * (PREVIEW_W + PREVIEW_GAP)
            if px - 10 <= x <= px + PREVIEW_W + 10:
                return i
        return None

    def overlay_hit(self, x, y):
        if not self.overlay_visible:
            return None
        if 930 <= y <= 1005:
            if 80 <= x <= 220:
                return "back"
            if 220 <= x <= 400:
                return "play"
            if 600 <= x <= 1830:
                return "seek"
        return None

    def activate_kb_key(self, key_id):
        self.kb_last_input = time.monotonic()
        if key_id == "SPACE":
            if len(self.query) < 60:
                self.query += " "
        elif key_id == "BACK":
            self.query = self.query[:-1]
        elif key_id == "CLEAR":
            self.query = ""
        elif key_id == "SEARCH":
            self.start_search()
            return
        elif key_id == "CLOSE":
            self.hide_keyboard()
            return
        else:
            if len(self.query) < 60:
                self.query += key_id
        self._ui_dirty = True

    def type_char(self, ch):
        if self.state == "results":
            self.set_state("search")
            self.show_keyboard()
        elif self.state == "search":
            self.show_keyboard()
        if len(self.query) < 60:
            self.query += ch
            self.kb_last_input = time.monotonic()
            self._ui_dirty = True

    def move_kb(self, dr, dc):
        r, c = self.kb_cursor
        nr = max(0, min(len(self.keys) - 1, r + dr))
        row = self.keys[nr]
        if dr != 0:
            # Pick the key nearest to the old key's centre.
            old = self.keys[r][c]
            cx = old["x"] + old["w"] // 2
            best = min(range(len(row)), key=lambda i: abs(row[i]["x"] + row[i]["w"] // 2 - cx))
            nc = best
        else:
            nc = max(0, min(len(row) - 1, c + dc))
        self.kb_cursor = [nr, nc]
        self.kb_last_input = time.monotonic()
        self._ui_dirty = True

    def move_preview(self, delta):
        if not self.previews:
            return
        sel = max(0, min(len(self.previews) - 1, self.preview_sel + delta))
        if sel != self.preview_sel:
            self.preview_sel = sel
        self.kb_last_input = time.monotonic()
        self._ui_dirty = True

    def search_nav(self, direction, now):
        self.kb_last_input = now
        if self.kb_focus in ("side_left", "side_right"):
            side = self.focused_side()
            if side == 0 and direction == "right":
                self.focus_keyboard()
            elif side == 1 and direction == "left":
                self.focus_keyboard()
            elif direction == "up" and KEYWORDS:
                self.keyword_sel = 0 if side == 0 else len(KEYWORDS) - 1
                self.focus_keywords(now)
            elif direction == "down":
                self.focus_previews(0 if side == 0 else len(self.previews) - 1)
            return
        if self.kb_focus == "keywords":
            if direction == "left":
                self.move_keyword(-1)
            elif direction == "right":
                self.move_keyword(1)
            elif direction == "down":
                if self.side_videos and self.keyword_sel == 0:
                    self.focus_side(0)
                elif self.side_videos and KEYWORDS and self.keyword_sel >= len(KEYWORDS) - 1:
                    self.focus_side(1)
                else:
                    self.focus_keyboard()
            return
        if self.kb_focus == "previews":
            if direction == "left":
                self.move_preview(-1)
            elif direction == "right":
                self.move_preview(1)
            elif direction == "up":
                if self.side_videos and self.previews and (
                        self.preview_sel == 0 or self.preview_sel == len(self.previews) - 1):
                    self.focus_side(0 if self.preview_sel == 0 else 1)
                else:
                    self.focus_keyboard()
            return
        if direction == "left":
            if self.kb_cursor[1] == 0 and self.side_videos:
                self.focus_side(0)
            else:
                self.move_kb(0, -1)
        elif direction == "right":
            r, c = self.kb_cursor
            if c >= len(self.keys[r]) - 1 and self.side_videos:
                self.focus_side(1)
            else:
                self.move_kb(0, 1)
        elif direction == "up":
            if self.kb_cursor[0] == 0:
                key = self.keys[0][self.kb_cursor[1]]
                kcx = key["x"] + key["w"] // 2
                rects = keyword_rects()
                if rects:
                    self.keyword_sel = min(
                        range(len(rects)),
                        key=lambda i: abs((rects[i][1] + rects[i][3]) // 2 - kcx))
                self.focus_keywords(now)
            else:
                self.move_kb(-1, 0)
        elif direction == "down":
            if self.kb_cursor[0] >= len(self.keys) - 1:
                self.focus_previews()
            else:
                self.move_kb(1, 0)

    def _ensure_visible(self):
        if self.results_sel < self.results_scroll:
            self.results_scroll = self.results_sel
        elif self.results_sel >= self.results_scroll + VISIBLE_ROWS:
            self.results_scroll = self.results_sel - VISIBLE_ROWS + 1
        self.results_scroll = max(0, min(self.results_scroll, max(0, len(self.results) - VISIBLE_ROWS)))

    def move_result(self, delta):
        if not self.results:
            return
        sel = max(0, min(len(self.results) - 1, self.results_sel + delta))
        if sel != self.results_sel:
            self.results_sel = sel
            self._ensure_visible()
            self._ui_dirty = True
            if self.results_sel >= len(self.results) - 4:
                self.load_more_results()

    # -------------------------------------------------------------- main loop

    def handle_exit_checks(self, now, buttons, lt):
        """Returns True when the user asked to leave ViceTube (combos / hotkey)."""
        fg_ok = getattr(self.input, "foreground_ok", lambda: True)()
        hotkey_now = fg_ok and bool(self.key_down(self.arcade_vk))
        hotkey_pressed = hotkey_now and not self.prev_hotkey
        self.prev_hotkey = hotkey_now
        if hotkey_pressed:
            self.log_msg("arcade key: closing ViceTube")
            return True
        if (buttons & LEAVE_COMBO) == LEAVE_COMBO:
            if self.combo_since is None:
                self.combo_since = now
            elif (now - self.combo_since) * 1000.0 >= COMBO_HOLD_MS:
                self.log_msg("leave combo held: closing ViceTube")
                return True
        else:
            self.combo_since = None
        if lt > 128 and (buttons & DOWN):
            if self.back_since is None:
                self.back_since = now
            elif (now - self.back_since) * 1000.0 >= BACK_HOLD_MS:
                self.log_msg("LT+Down held: closing ViceTube")
                return True
        else:
            self.back_since = None
        return False

    def run(self):
        self.log_msg("started keyboard_mouse={}".format(self.keyboard_mouse))
        self.set_state("search")
        self.kb_visible = False
        self.kb_focus = "kb"
        self.start_preview_thumbnails()
        self.refresh_daily_previews()
        self.side_videos = [
            SideVideo(SIDE_VIDEO_ID, SIDE_VIDEO_X, SIDE_VIDEO_Y, SIDE_VIDEO_W, SIDE_VIDEO_H,
                      self.ytdlp, self.ffmpeg, self.log, SIDE_VIDEO_STILL),
            SideVideo(SIDE_VIDEO_ID_RIGHT, SIDE_VIDEO_X_RIGHT, SIDE_VIDEO_Y, SIDE_VIDEO_W,
                      SIDE_VIDEO_H, self.ytdlp, self.ffmpeg, self.log, SIDE_VIDEO_STILL_RIGHT),
        ]
        for sv in self.side_videos:
            sv.start()
        end = False
        try:
            while not self.stop and not end:
                now = time.monotonic()
                if now - self._last_marker >= 0.5:
                    self._last_marker = now
                    try:
                        self.touch_marker()
                    except Exception:
                        pass
                if self.should_exit():
                    self.log_msg("TV page closed or game closed")
                    break
                if self.message and now >= self.message_until:
                    self.message = ""
                    self._ui_dirty = True

                # input
                g = self.input.pad()
                buttons = int(g.wButtons) if g is not None else 0
                lt = int(g.bLeftTrigger) if g is not None else 0
                rt = int(g.bRightTrigger) if g is not None else 0
                lx = int(g.sThumbLX) if g is not None else 0
                ry = int(g.sThumbRY) if g is not None else 0
                pressed = buttons & ~self.prev_buttons
                # stick as a one-shot direction edge
                if abs(lx) < 9000:
                    self.stick_latch = False
                elif lx < -22000 and not self.stick_latch:
                    self.stick_latch = True
                    if not (buttons & LEFT):
                        pressed |= LEFT
                elif lx > 22000 and not self.stick_latch:
                    self.stick_latch = True
                    if not (buttons & RIGHT):
                        pressed |= RIGHT

                if pressed & FULLSCREEN_BTN:
                    self.toggle_fullscreen()

                fps_key_now = bool(self.key_down(FPS60_VK))
                if fps_key_now and not self.prev_fps60_key and self.state == "playing":
                    self.toggle_fps60()
                self.prev_fps60_key = fps_key_now

                fs_key_now = bool(self.key_down(FULLSCREEN_VK))
                if fs_key_now and not self.prev_fullscreen_key and self.state == "playing":
                    self.toggle_fullscreen()
                self.prev_fullscreen_key = fs_key_now

                keys = set(self.input.keys())
                mx, my, mclick, mmoved = self.input.mouse()
                mback = bool(getattr(self.input, "back_pressed", False))
                self.mouse_ui = (mx, my)
                self.mouse_moved_ui = mmoved
                if mmoved or mclick:
                    self.mouse_seen_at = now

                if self.handle_exit_checks(now, buttons, lt):
                    break

                if self.state == "search":
                    end = self.step_search(now, pressed, buttons, keys, mx, my, mclick, mmoved, mback)
                elif self.state == "searching":
                    end = self.step_searching(now, pressed, buttons, keys, mx, my, mclick, mmoved, mback)
                elif self.state == "results":
                    end = self.step_results(now, pressed, buttons, keys, mx, my, mclick, mmoved, mback)
                elif self.state == "loading":
                    end = self.step_loading(now, pressed, buttons, keys, mx, my, mclick, mmoved, mback)
                elif self.state == "playing":
                    end = self.step_playing(now, pressed, buttons, keys, lx, ry, lt, rt,
                                            mx, my, mclick, mmoved, mback)
                else:
                    self.set_state("search")

                # While video waits on a network stall or a stream restart, keep the TV
                # picture alive so the TV mod does not fall back to the minigame screen.
                player = self.player
                if (self.state == "playing" and player is not None
                        and now - max(player.last_commit, self._last_alive_commit) >= 0.35):
                    self._last_alive_commit = now
                    if player.frame_lock.acquire(timeout=0.02):
                        try:
                            self.shm.commit()
                        finally:
                            player.frame_lock.release()

                self.prev_buttons = buttons
                time.sleep(0.008)
        except Exception as exc:
            self.log_msg("crashed: {!r}".format(exc))
        finally:
            if self.player is not None:
                try:
                    self.player.stop()
                except Exception:
                    pass
                self.player = None
            for sv in self.side_videos:
                try:
                    sv.stop()
                except Exception:
                    pass
            self.side_videos = []
            try:
                self.shm.reset_size()
            except Exception:
                pass
            try:
                self.out.seq = self.shm.seq
            except Exception:
                pass
            self.log_msg("closed")
        return True

    # -------------------------------------------------------------- per-state steps

    def step_search(self, now, pressed, buttons, keys, mx, my, mclick, mmoved, mback=False):
        # Auto-hide keyboard after idle (not while the previews have the highlight).
        if (self.kb_visible and self.kb_focus == "kb"
                and now - self.kb_last_input >= KB_HIDE_SECONDS and not self.search_busy):
            self.hide_keyboard()
        # Physical keyboard
        for k in keys:
            if k in ("up", "down", "left", "right"):
                if self.kb_visible:
                    self.search_nav(k, now)
                continue
            if k == "backspace":
                self.kb_last_input = now
                self.query = self.query[:-1]
                self.show_keyboard()
                self._ui_dirty = True
            elif k == "space":
                if self.kb_visible and self.kb_focus == "previews":
                    self.play_preview(self.preview_sel)
                    return False
                if self.kb_visible and self.kb_focus == "keywords":
                    self.activate_keyword()
                    return False
                if self.kb_visible and self.kb_focus in ("side_left", "side_right"):
                    self.play_side(self.focused_side())
                    return False
                if self.kb_visible:
                    self.activate_kb_key("SPACE")
                else:
                    self.show_keyboard()
            elif k == "enter":
                if self.kb_visible and self.kb_focus == "previews":
                    self.play_preview(self.preview_sel)
                    return False
                if self.kb_visible and self.kb_focus == "keywords":
                    self.activate_keyword()
                    return False
                if self.kb_visible and self.kb_focus in ("side_left", "side_right"):
                    self.play_side(self.focused_side())
                    return False
                self.start_search()
                return False
            elif k == "escape":
                if self.kb_visible:
                    if self.kb_focus in ("previews", "keywords", "side_left", "side_right"):
                        self.focus_keyboard()
                    else:
                        self.hide_keyboard()
                else:
                    return True
            elif len(k) == 1:
                self.type_char(k)
        # Controller
        if pressed & (LEFT | RIGHT | UP | DOWN):
            if not self.kb_visible:
                self.show_keyboard()
            if pressed & LEFT:
                self.search_nav("left", now)
            if pressed & RIGHT:
                self.search_nav("right", now)
            if pressed & UP:
                self.search_nav("up", now)
            if pressed & DOWN:
                self.search_nav("down", now)
        if pressed & A_BTN:
            if self.kb_visible:
                if self.kb_focus == "previews":
                    self.play_preview(self.preview_sel)
                    return False
                if self.kb_focus == "keywords":
                    self.activate_keyword()
                    return False
                if self.kb_focus in ("side_left", "side_right"):
                    self.play_side(self.focused_side())
                    return False
                r, c = self.kb_cursor
                self.activate_kb_key(self.keys[r][c]["id"])
            else:
                self.show_keyboard()
        if pressed & START_BTN:
            # Xbox Menu button acts like Enter: play a chosen preview or start the search.
            if self.kb_visible and self.kb_focus == "previews":
                self.play_preview(self.preview_sel)
                return False
            if self.kb_visible and self.kb_focus == "keywords":
                self.activate_keyword()
                return False
            if self.kb_visible and self.kb_focus in ("side_left", "side_right"):
                self.play_side(self.focused_side())
                return False
            self.kb_last_input = now
            self.start_search()
            return False
        if pressed & Y_BTN:
            self.show_keyboard()
        if pressed & B_BTN:
            if self.kb_visible:
                if self.kb_focus in ("previews", "keywords", "side_left", "side_right"):
                    self.focus_keyboard()
                else:
                    self.hide_keyboard()
            else:
                return True
        if pressed & X_BTN:
            # delete one character
            self.kb_last_input = now
            self.query = self.query[:-1]
            self._ui_dirty = True
        # Mouse
        if mback:
            if self.kb_focus in ("previews", "keywords", "side_left", "side_right"):
                self.focus_keyboard()
            elif self.kb_visible:
                self.hide_keyboard()
        if mmoved:
            si = self.side_index_at(mx, my)
            pi = self.preview_at(mx, my)
            if si is not None:
                if self.focused_side() != si:
                    self.focus_side(si)
            elif pi is not None and (pi != self.preview_sel or self.kb_focus != "previews"):
                self.preview_sel = pi
                self.focus_previews()
            elif self.kb_visible:
                hit = self.kb_key_at(mx, my)
                if hit and ((hit[0], hit[1]) != tuple(self.kb_cursor) or self.kb_focus != "kb"):
                    self.kb_cursor = [hit[0], hit[1]]
                    self.focus_keyboard()
        if mclick:
            self.kb_last_input = now
            si = self.side_index_at(mx, my)
            if si is not None:
                self.focus_side(si)
                self.play_side(si)
                return False
            kw = self.keyword_at(mx, my)
            if kw:
                self.query = kw
                self.start_search()
                return False
            pi = self.preview_at(mx, my)
            if pi is not None:
                self.preview_sel = pi
                self.play_preview(pi)
                return False
            if self.kb_visible:
                hit = self.kb_key_at(mx, my)
                if hit:
                    self.kb_focus = "kb"
                    self.kb_cursor = [hit[0], hit[1]]
                    self.activate_kb_key(hit[2]["id"])
            else:
                # Click anywhere on the prompt or search box wakes the keyboard.
                self.show_keyboard()
        self.push_frame()
        return False

    def step_searching(self, now, pressed, buttons, keys, mx, my, mclick, mmoved, mback=False):
        self.poll_search()
        if self.state != "searching":
            self.push_frame(force=True)
            return False
        if pressed & (B_BTN | X_BTN) or "escape" in keys or mback:
            self.search_token += 1
            self.search_busy = False
            self.set_state("results" if self.results else "search")
            if self.state == "search":
                self.show_keyboard()
            self.push_frame(force=True)
            return False
        self.push_frame()
        return False

    def step_results(self, now, pressed, buttons, keys, mx, my, mclick, mmoved, mback=False):
        # physical typing starts a new search edit
        for k in keys:
            if k in ("up", "down", "left", "right"):
                if k == "up":
                    self.move_result(-1)
                elif k == "down":
                    self.move_result(1)
            elif k == "enter":
                self.play_result(self.results_sel)
                return False
            elif k in ("escape", "backspace"):
                self.set_state("search")
                self.show_keyboard()
                return False
            elif len(k) == 1:
                self.type_char(k)
            elif k == "space":
                self.play_result(self.results_sel)
                return False
        if pressed & UP:
            self.move_result(-1)
        if pressed & DOWN:
            self.move_result(1)
        if pressed & LB:
            self.move_result(-len(self.results))
        if pressed & RB:
            self.move_result(len(self.results))
        if pressed & (A_BTN | START_BTN):
            if self.results:
                self.play_result(self.results_sel)
            return False
        if pressed & Y_BTN:
            self.set_state("search")
            self.show_keyboard()
            return False
        if pressed & B_BTN:
            self.set_state("search")
            self.show_keyboard()
            return False
        if mback:
            self.set_state("search")
            self.show_keyboard()
            return False
        if mmoved:
            row = self.result_row_at(mx, my)
            if row is not None and row != self.results_sel:
                self.results_sel = row
                self._ui_dirty = True
                if self.results_sel >= len(self.results) - 4:
                    self.load_more_results()
            if 130 <= my <= 240 and not self.kb_visible:
                pass
        if mclick:
            row = self.result_row_at(mx, my)
            if row is not None:
                self.results_sel = row
                self.play_result(row)
                return False
            if 130 <= my <= 245:
                self.set_state("search")
                self.show_keyboard()
                return False
        self.push_frame()
        return False

    def step_loading(self, now, pressed, buttons, keys, mx, my, mclick, mmoved, mback=False):
        self.poll_resolve()
        if self.state == "playing":
            return False
        if self.state in ("results", "search"):
            self.push_frame(force=True)
            return False
        if pressed & (B_BTN | X_BTN) or "escape" in keys or "backspace" in keys or mback:
            self.resolve_token += 1
            self.resolve_result = None
            if self.play_origin == "search":
                self.set_state("search")
                self.show_keyboard()
            else:
                self.set_state("results")
            self.push_frame(force=True)
            return False
        self.push_frame()
        return False

    def step_playing(self, now, pressed, buttons, keys, lx, ry, lt, rt, mx, my, mclick, mmoved, mback=False):
        player = self.player
        if player is None:
            self.return_from_play()
            return False
        # 60 fps mode only applies in true fullscreen. Switch the stream when fullscreen
        # turns on or off, or when the 60 fps toggle changes while fullscreen is on.
        want_mode = 60 if self.fps60_active() else 30
        if want_mode != self.play_mode:
            self.restart_for_mode(want_mode, player)
            return False
        # Too far behind the sound: restart the streams at the current audio position.
        if player.resync_request is not None and not player.paused:
            pos = float(player.resync_request)
            player.resync_request = None
            if self.info is not None:
                if player.duration > 0:
                    pos = min(pos, max(0.0, player.duration - 1.5))
                pos = max(0.0, pos)
                self.log_msg("resync {:.1f}s".format(pos))
                self.start_streams(self.info, pos)
            else:
                self.stop_playback(go_results=True)
            return False
        # playback finished?
        if player.ended.is_set() and not player.paused:
            # Give a moment for audio done / slow frame? Video EOF means done.
            err = player.error
            frames = player.frames
            self.log_msg("playback ended frames={} error={}".format(frames, err))
            if frames == 0:
                stderr = player.stderr_text()
                self.log_msg("playback failed with no frames stderr={!r}".format(stderr[-300:]))
                if self.play_retries < MAX_PLAY_RETRIES and self.current_item is not None:
                    # The first stream connection can fail now and then. Get a fresh URL and
                    # try again; the last retry uses a simpler 1080p H.264 stream.
                    self.play_retries += 1
                    fallback = self.play_retries >= MAX_PLAY_RETRIES
                    item = self.current_item
                    self.stop_playback(go_results=False)
                    self.log_msg("retry {} fallback={}".format(self.play_retries, fallback))
                    self._resolve_item(item, fallback=fallback)
                    self.push_frame(force=True)
                    return False
                msg = "Playback failed. Check your internet connection."
                if err:
                    msg = "Playback failed: {}".format(err)
                self.stop_playback(go_results=True, message=msg)
                self.push_frame(force=True)
                return False
            self.stop_playback(go_results=True)
            self.push_frame(force=True)
            return False

        any_input = False
        # Hold RT to fast forward and LT to rewind in steps while the trigger is held.
        scrub = 0
        if rt > 128:
            scrub = 1
        elif lt > 128 and not (buttons & DOWN):
            scrub = -1
        if scrub:
            if scrub != self.scrub_dir:
                self.scrub_dir = scrub
                self.scrub_next = now
            if now >= self.scrub_next:
                self.scrub_next = now + SCRUB_INTERVAL
                if not player.is_live and player.duration > 0:
                    pos = player.progress() + scrub * SCRUB_STEP
                    pos = max(0.0, min(pos, max(0.0, player.duration - 1.5)))
                    self.seek_to(pos)
                    return False
        else:
            self.scrub_dir = 0
        # Right stick up/down changes the volume, with repeat while held.
        vdir = 0
        if ry > 20000:
            vdir = 1
        elif ry < -20000:
            vdir = -1
        if vdir:
            if vdir != self.rstick_vol_dir:
                self.rstick_vol_dir = vdir
                self.rstick_vol_next = now + 0.35
                self.adjust_volume(5 * vdir)
                any_input = True
            elif now >= self.rstick_vol_next:
                self.rstick_vol_next = now + 0.12
                self.adjust_volume(5 * vdir)
                any_input = True
        else:
            self.rstick_vol_dir = 0
        # Controller
        if pressed & (A_BTN | X_BTN | START_BTN):
            self.toggle_pause()
        if pressed & FPS60_BTN:
            self.toggle_fps60()
        if (pressed & B_BTN) or mback:
            self.stop_playback(go_results=True)
            self.push_frame(force=True)
            return False
        combo_held = (buttons & LEAVE_COMBO) == LEAVE_COMBO
        if not combo_held:
            if pressed & LEFT or pressed & LB:
                self.seek_to(player.progress() - SEEK_STEP)
                return False
            if pressed & RIGHT or pressed & RB:
                self.seek_to(player.progress() + SEEK_STEP)
                return False
        if pressed & UP:
            self.adjust_volume(5)
            any_input = True
        if pressed & DOWN:
            self.adjust_volume(-5)
            any_input = True
        # Keyboard
        for k in keys:
            if k == "space":
                self.toggle_pause()
            elif k == "escape" or k == "backspace":
                self.stop_playback(go_results=True)
                self.push_frame(force=True)
                return False
            elif k == "left":
                self.seek_to(player.progress() - SEEK_STEP)
                return False
            elif k == "right":
                self.seek_to(player.progress() + SEEK_STEP)
                return False
            elif k == "up":
                self.adjust_volume(5)
                any_input = True
            elif k == "down":
                self.adjust_volume(-5)
                any_input = True
        # Mouse (read with raw input, so it works in controller mode too)
        player.cursor = (float(mx), float(my)) if self.mouse_cursor_shown(now) else None
        if mmoved:
            if self.overlay_visible:
                if now - self.overlay_rendered_at >= 0.4:
                    self.show_overlay()
            else:
                # Wake the controls bar when the pointer moves.
                self.show_overlay()
                self._redraw_overlay(force=True)
            any_input = True
        if mclick:
            was_visible = self.overlay_visible
            self.show_overlay()
            if not was_visible:
                self._redraw_overlay(force=True)
                return False
            hit = self.overlay_hit(mx, my)
            if hit == "back":
                self.stop_playback(go_results=True)
                self.push_frame(force=True)
                return False
            if hit == "play":
                self.toggle_pause()
                return False
            if hit == "seek":
                dur = float((self.info or {}).get("duration") or player.duration or 0)
                if dur > 0:
                    frac = max(0.0, min(1.0, (mx - 680.0) / (1800.0 - 680.0)))
                    self.seek_to(frac * dur)
                return False
            if hit is not None:
                return False
            # click on the picture: play/pause
            self.toggle_pause()
            return False

        if any_input and not self.overlay_visible:
            self.show_overlay()

        # Overlay visibility and refresh
        if player.paused:
            self.overlay_visible = True
            if self._overlay_rgba is None or now - self.overlay_rendered_at >= 0.3:
                self._redraw_overlay(force=True)
            elif now - self._last_commit >= 0.45:
                # keep the TV quick even while paused
                if player.frame_lock.acquire(timeout=0.05):
                    try:
                        if self._overlay_rgba is not None:
                            self.shm.begin_write()
                            try:
                                blend_overlay(self.shm.view, self._overlay_rgba)
                                if self.mouse_cursor_shown(now):
                                    blend_cursor(self.shm.view, self.mouse_ui)
                            finally:
                                self.shm.end_write()
                        else:
                            self.shm.commit()
                        player.last_commit = now
                        self._last_commit = now
                    finally:
                        player.frame_lock.release()
        else:
            if self.overlay_visible and now >= self.overlay_until:
                self.hide_overlay()
            elif self.overlay_visible:
                if now - self.overlay_rendered_at >= 0.25:
                    self._redraw_overlay()
        return False

    # -------------------------------------------------------------- drawing

    def render_ui(self, now):
        img = self.bg.copy()
        d = ImageDraw.Draw(img)
        # header
        sub = {"search": "", "searching": "", "results": "Results",
               "loading": "Loading"}.get(self.state, "")
        logo = header_logo()
        if logo is not None:
            img.alpha_composite(logo, (HEADER_LOGO_X, HEADER_LOGO_Y))
            sub_x = HEADER_LOGO_X + logo.width + 14
        else:
            title = "ViceTube"
            d.text((96, 76), title, font=F("bold", 46), fill=(255, 255, 255, 255), anchor="lm")
            tw = d.textlength(title, font=F("bold", 46))
            sub_x = 96 + tw + 18
        d.text((sub_x, 78), sub, font=F("light", 40), fill=SUB, anchor="lm")
        # search box
        if self.state == "search":
            bx0, by0, bx1, by1 = SEARCH_BOX_TOP
            qsize, psize, hsize, pad, rad = 36, 32, 22, 30, 22
        else:
            bx0, by0, bx1, by1 = SEARCH_BOX_ROW
            qsize, psize, hsize, pad, rad = 48, 42, 26, 40, 28
        d.rounded_rectangle([bx0, by0, bx1, by1], radius=rad, fill=(0, 0, 0, 255),
                            outline=(120, 96, 230, 160), width=2)
        qf = F("bold", qsize)
        if self.query:
            shown = self.query
            while d.textlength(shown, font=qf) > (bx1 - bx0 - 2 * pad - 10) and len(shown) > 1:
                shown = shown[1:]
            d.text((bx0 + pad, (by0 + by1) // 2), shown, font=qf, fill=TEXT, anchor="lm")
            tx = bx0 + pad + d.textlength(shown, font=qf) + 8
        else:
            d.text((bx0 + pad, (by0 + by1) // 2), "Type to search ViceTube...", font=F("regular", psize),
                   fill=DIM, anchor="lm")
            tx = bx0 + pad + 2
        if self.kb_visible and int(now * 2) % 2 == 0:
            ch = (by1 - by0) // 2 - 10
            cy = (by0 + by1) // 2
            d.rectangle([tx, cy - ch, tx + 4, cy + ch], fill=ACCENT)

        # search-box hint right side
        if self.kb_visible:
            hint = "Keyboard hides after 5 s"
            d.text((bx1 - pad + 4, (by0 + by1) // 2), hint, font=F("regular", hsize), fill=DIM, anchor="rm")
        if self.state == "search":
            self.draw_keywords(d)

        if self.state == "searching":
            self.draw_centered_spinner(d, img, "Searching ViceTube...")
            hint_bar(d, 1042, [
                ("pill", "B", None), ("text", "Cancel", None),
                ("gap", None, None),
                ("pill", "F7", "key"), ("text", "Back to Game", None),
            ] + fullscreen_hints(self.fullscreen_active(), self.fps60))
        elif self.state == "search":
            self.draw_side_video(d, img)
            if self.kb_visible:
                self.draw_keyboard(d, img)
                if self.kb_focus == "previews":
                    hint_segments = [
                        ("pill", "A", None), ("text", "Play", None),
                        ("gap", None, None),
                        ("pill", "", "left"), ("pill", "", "right"), ("text", "Choose", None),
                        ("gap", None, None),
                        ("pill", "", "up"), ("text", "Keyboard", None),
                        ("gap", None, None),
                        ("pill", "B", None), ("text", "Back", None),
                    ]
                elif self.kb_focus in ("side_left", "side_right"):
                    back_pill = ("pill", "", "right") if self.kb_focus == "side_left" else ("pill", "", "left")
                    hint_segments = [
                        ("pill", "A", None), ("text", "Play", None),
                        ("gap", None, None),
                        back_pill, ("text", "Keyboard", None),
                        ("gap", None, None),
                        ("pill", "", "down"), ("text", "Previews", None),
                        ("gap", None, None),
                        ("pill", "B", None), ("text", "Back", None),
                    ]
                elif self.kb_focus == "keywords":
                    hint_segments = [
                        ("pill", "A", None), ("text", "Search", None),
                        ("gap", None, None),
                        ("pill", "", "left"), ("pill", "", "right"), ("text", "Choose", None),
                        ("gap", None, None),
                        ("pill", "", "down"), ("text", "Keyboard", None),
                        ("gap", None, None),
                        ("pill", "B", None), ("text", "Back", None),
                    ]
                else:
                    hint_segments = [
                        ("pill", "A", None), ("text", "Type", None),
                        ("gap", None, None),
                        ("pill", "", "left"), ("pill", "", "right"), ("pill", "", "up"), ("pill", "", "down"),
                        ("text", "Move", None),
                        ("gap", None, None),
                        ("pill", "Menu", None), ("text", "Search", None),
                        ("gap", None, None),
                        ("pill", "B", None), ("text", "Close", None),
                    ]
                hint_segments = hint_segments + fullscreen_hints(self.fullscreen_active(), self.fps60)
                hint_bar(d, 1042, hint_segments)
            else:
                hint_bar(d, 1042, [
                    ("pill", "A", None), ("text", "Keyboard", None),
                    ("gap", None, None),
                    ("pill", "B", None), ("text", "Back to Game", None),
                ] + fullscreen_hints(self.fullscreen_active(), self.fps60))
            self.draw_previews(img)
        elif self.state == "results":
            self.draw_results(d, img)
            if self.results:
                d.text((1770, 1041), "{} / {}".format(self.results_sel + 1, len(self.results)),
                       font=F("regular", 32), fill=(222, 220, 238, 255), anchor="rm")
            if self.search_busy:
                label = "Loading more..." if self.search_append else "Searching..."
                draw_spinner(d, 168, 1042, 16, now)
                d.text((198, 1041), label, font=F("bold", 26), fill=ACCENT, anchor="lm")
            hint_bar(d, 1042, [
                ("pill", "A", None), ("text", "Play", None),
                ("gap", None, None),
                ("pill", "Y", None), ("text", "Search", None),
                ("gap", None, None),
                ("pill", "", "up"), ("pill", "", "down"), ("text", "Choose", None),
                ("gap", None, None),
                ("pill", "B", None), ("text", "Back", None),
            ] + fullscreen_hints(self.fullscreen_active(), self.fps60))
        elif self.state == "loading":
            self.draw_loading(d, img, now)
        # message banner
        if self.message:
            mf = F("bold", 30)
            mw = int(d.textlength(self.message, font=mf)) + 70
            mx0 = (W - mw) // 2
            d.rounded_rectangle([mx0, 250, mx0 + mw, 316], radius=24,
                                fill=(30, 16, 44, 230), outline=(220, 120, 190, 180), width=2)
            d.text((W // 2, 283), self.message, font=mf, fill=(255, 224, 240, 255), anchor="mm")
        self._ui_base_img = img
        cursor_shown = self.mouse_cursor_shown(now)
        self._cursor_drawn = cursor_shown
        self._cursor_state = (int(self.mouse_ui[0]), int(self.mouse_ui[1]), cursor_shown)
        if cursor_shown:
            img = img.copy()
            self._draw_mouse_cursor(img)
        return img

    def draw_centered_spinner(self, d, img, text):
        # Sit below the Vice City sign and above the bottom hint bar.
        draw_spinner(d, W // 2, 848, 28, time.monotonic())
        d.text((W // 2, 914), text, font=F("bold", 40), fill=TEXT, anchor="mm")
        d.text((W // 2, 960), "\"" + fit_text(d, self.query, F("regular", 28), 1200) + "\"",
               font=F("regular", 28), fill=DIM, anchor="mm")

    def draw_side_video(self, d, img):
        for i, sv in enumerate(self.side_videos):
            x, y, w, h = sv.x, sv.y, sv.w, sv.h
            frame = None
            data, _seq = sv.latest()
            if data is not None:
                try:
                    frame = Image.frombuffer("RGBA", (w, h), data, "raw", "RGBA", 0, 1)
                except Exception:
                    frame = None
            if frame is not None:
                img.paste(frame, (x, y), side_video_mask(w, h))
            else:
                still = side_video_still(sv.still_path)
                if still is not None:
                    img.paste(still, (x, y), side_video_mask(w, h))
                else:
                    d.rounded_rectangle([x, y, x + w - 1, y + h - 1], radius=SIDE_VIDEO_RADIUS,
                                        fill=(14, 11, 32, 225))
                    cx, cy = x + w // 2, y + h // 2
                    d.ellipse([cx - 34, cy - 34, cx + 34, cy + 34], fill=(255, 45, 170, 255))
                    d.polygon([(cx - 10, cy - 16), (cx + 16, cy), (cx - 10, cy + 16)],
                              fill=(255, 255, 255, 255))
            self._side_outline(d, i, sv)

    def draw_keywords(self, d):
        mx, my = self.mouse_ui
        for i, (label, x0, y0, x1, y1) in enumerate(keyword_rects()):
            hover = self.mouse_moved_ui and x0 <= mx <= x1 and y0 <= my <= y1
            selected = (self.kb_focus == "keywords" and i == self.keyword_sel)
            fill = (120, 118, 138, 245) if hover or selected else (88, 86, 104, 225)
            d.rounded_rectangle([x0, y0, x1, y1], radius=(y1 - y0) // 2, fill=fill)
            if selected:
                d.rounded_rectangle([x0 - 3, y0 - 3, x1 + 3, y1 + 3], radius=(y1 - y0) // 2 + 3,
                                    outline=(255, 45, 170, 255), width=3)
            d.text(((x0 + x1) // 2, (y0 + y1) // 2 - 1), label, font=F("bold", KEYWORD_FONT),
                   fill=(255, 255, 255, 255), anchor="mm")

    def draw_keyboard(self, d, img):
        sel_r, sel_c = self.kb_cursor
        kb_focused = (self.kb_focus == "kb")
        for r, row in enumerate(self.keys):
            for c, k in enumerate(row):
                x, y, w, h = k["x"], k["y"], k["w"], k["h"]
                selected = kb_focused and (r == sel_r and c == sel_c)
                hover = self.mouse_moved_ui and k["x"] <= self.mouse_ui[0] <= k["x"] + k["w"] and k["y"] <= self.mouse_ui[1] <= k["y"] + k["h"]
                if selected:
                    d.rounded_rectangle([x - 3, y - 3, x + w + 3, y + h + 3], radius=13,
                                        fill=(120, 86, 235, 170))
                fill = (238, 236, 250, 245) if selected else ((34, 28, 62, 225) if not hover else (50, 42, 86, 235))
                outline = (255, 255, 255, 255) if selected else (120, 104, 190, 140)
                d.rounded_rectangle([x, y, x + w, y + h], radius=11, fill=fill, outline=outline, width=2)
                label = k["label"]
                fsize = 31 if len(label) == 1 else 22
                d.text((x + w // 2, y + h // 2 - 1), label, font=F("bold", fsize),
                       fill=(20, 18, 32, 255) if selected else TEXT, anchor="mm")

    def draw_previews(self, img):
        if not self.previews:
            return
        n = len(self.previews)
        total = n * PREVIEW_W + (n - 1) * PREVIEW_GAP
        x0 = (W - total) // 2
        tw, th = PREVIEW_W - 8, PREVIEW_THUMB_H - 4
        for i, item in enumerate(self.previews):
            selected = (self.kb_focus == "previews" and i == self.preview_sel)
            card = Image.new("RGBA", (PREVIEW_W, PREVIEW_CARD_H), (0, 0, 0, 0))
            cd = ImageDraw.Draw(card)
            cd.rounded_rectangle([0, 0, PREVIEW_W - 1, PREVIEW_CARD_H - 1], radius=16,
                                 fill=(14, 11, 32, 225))
            thumb = self.preview_thumb_for(item["id"])
            if thumb is not None:
                th_img = thumb.resize((tw, th), Image.BILINEAR).convert("RGBA")
                mask = Image.new("L", (tw, th), 0)
                ImageDraw.Draw(mask).rounded_rectangle([0, 0, tw - 1, th - 1], radius=12, fill=255)
                card.paste(th_img, (4, 4), mask)
            else:
                cd.rounded_rectangle([4, 4, 4 + tw - 1, 4 + th - 1], radius=12, fill=(22, 13, 40, 255))
                cx, cy = 4 + tw // 2, 4 + th // 2
                cd.ellipse([cx - 26, cy - 26, cx + 26, cy + 26], fill=(255, 45, 170, 255))
                cd.polygon([(cx - 8, cy - 12), (cx + 12, cy), (cx - 8, cy + 12)], fill=(255, 255, 255, 255))
            lines = wrap_text(cd, item["title"], F("regular", 17), PREVIEW_W - 16, max_lines=2)
            ty = PREVIEW_THUMB_H + 7
            for ln in lines[:2]:
                cd.text((PREVIEW_W // 2, ty), ln, font=F("regular", 16), fill=TEXT, anchor="ma")
                ty += 18
            outline = (255, 45, 170, 255) if selected else (120, 104, 190, 150)
            cd.rounded_rectangle([0, 0, PREVIEW_W - 1, PREVIEW_CARD_H - 1], radius=16,
                                 outline=outline, width=3 if selected else 2)
            px = x0 + i * (PREVIEW_W + PREVIEW_GAP)
            py = PREVIEW_Y
            if selected:
                nw = int(round(PREVIEW_W * 1.05))
                nh = int(round(PREVIEW_CARD_H * 1.05))
                card = card.resize((nw, nh), Image.LANCZOS)
                px -= (nw - PREVIEW_W) // 2
                py -= (nh - PREVIEW_CARD_H) // 2
            img.alpha_composite(card, (px, py))

    def draw_results(self, d, img):
        if not self.results:
            d.text((W // 2, 540), "No results found", font=F("bold", 48), fill=TEXT, anchor="mm")
            d.text((W // 2, 612), "Press Y or type to search again", font=F("regular", 32),
                   fill=DIM, anchor="mm")
            return
        self.ensure_scroll_for_draw()
        for row_i in range(VISIBLE_ROWS):
            idx = self.results_scroll + row_i
            if idx >= len(self.results):
                break
            r = self.results[idx]
            x, y = 150, RESULTS_Y + row_i * (ROW_H + ROW_GAP)
            w = 1620
            selected = (idx == self.results_sel)
            if selected:
                d.rounded_rectangle([x - 6, y - 6, x + w + 6, y + ROW_H + 6], radius=26,
                                    fill=(190, 50, 140, 255), outline=(255, 100, 190, 255), width=3)
            else:
                d.rounded_rectangle([x, y, x + w, y + ROW_H], radius=22, fill=(18, 14, 40, 160))
            # thumbnail
            tw, th = 208, 117
            tx, ty = x + 16, y + (ROW_H - th) // 2
            thumb = self.thumb_for(r["id"])
            if thumb is not None:
                img.alpha_composite(thumb.resize((tw, th), Image.BILINEAR).convert("RGBA"), (tx, ty))
            else:
                d.rounded_rectangle([tx, ty, tx + tw, ty + th], radius=10, fill=(12, 10, 26, 255))
                cx, cy = tx + tw // 2, ty + th // 2
                d.rounded_rectangle([cx - 30, cy - 22, cx + 30, cy + 22], radius=8, fill=RED)
                d.polygon([(cx - 8, cy - 11), (cx + 12, cy), (cx - 8, cy + 11)], fill=WHITE)
            # text
            d.text((tx + tw + 28, y + 44), fit_text(d, r["title"], F("bold", 36), 1180),
                   font=F("bold", 36), fill=TEXT, anchor="lm")
            sub_parts = [p for p in (r.get("channel") or "", format_time(r.get("duration") or 0)
                                     if r.get("duration") else "") if p]
            d.text((tx + tw + 28, y + 96), "  ·  ".join(sub_parts), font=F("regular", 27),
                   fill=SUB, anchor="lm")
            if selected:
                d.text((x + w - 30, y + ROW_H // 2), "A", font=F("bold", 26),
                       fill=(255, 255, 255, 255), anchor="rm")

    def ensure_scroll_for_draw(self):
        self._ensure_visible()

    def draw_loading(self, d, img, now):
        cx, cy = W // 2, 725
        draw_spinner(d, cx, cy, 58, now)
        d.text((W // 2, 838), "Loading video...", font=F("bold", 48), fill=TEXT, anchor="mm")
        d.text((W // 2, 902), fit_text(d, self.current_title, F("regular", 34), 1300),
               font=F("regular", 34), fill=DIM, anchor="mm")
        d.text((W // 2, 988), "Searching ViceTube", font=F("regular", 28),
               fill=SUB, anchor="mm")
        hint_bar(d, 1042, [
            ("pill", "B", None), ("text", "Cancel", None),
            ("gap", None, None),
            ("pill", "F7", "key"), ("text", "Back to Game", None),
        ] + fullscreen_hints(self.fullscreen_active(), self.fps60))


if __name__ == "__main__":
    # Small standalone preview of the search page (for development checks).
    class _Out:
        w, h = 1920, 1080
        seq = 0

    def _log(m):
        print(m)

    app = YoutubeApp(_Out(), _log)
    app.render_ui(time.monotonic()).convert("RGB").save(os.path.join(HERE, "youtube-preview.png"))
    print("wrote preview")
