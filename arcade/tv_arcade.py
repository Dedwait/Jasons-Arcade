"""PS2 arcade on the in-game TV page.

Started from the TV page (X on the first page). Shows the emulators from
emulators.json, then the games in the chosen emulator's roms folder, on the TV.
The UI is drawn on a 1920x1080 canvas and scaled to the game's detected
resolution (1080p, 1440p, or 4K); frames go to the TV mod through shared memory
Local\\PS2VI-TV and the PS2VI folder's tv-live.rgba. It takes the controller, the
keyboard, or the mouse and starts the chosen emulator.

Emulator kinds:
  tv      a custom build (PS2TV, Project64 TV, Dolphin TV or Xemu TV): sends its own pictures
          directly to the TV shared memory; PS2TV uses -nogui, the others use their args
  window  any other emulator: starts in a window that is put behind the game,
          and the arcade copies that window to the TV

Pad (Xbox layout):
  Emulators: Left/Right choose   LB/RB first/last   A open   B back to the game page
  Games:     Left/Right choose   LB/RB first/last   A play (resume if a saved state exists)
             X start fresh        B back to the emulators
  In a game: hold LT + Down for 1 s -> back to the arcade (PCSX2 saves state on exit)
             LB + RB + L3 + R3 (held 2 s) -> close the emulator and go back to the game page
  Fullscreen: F11 toggles true fullscreen on the player's monitor (also while ViceTube
             runs); ViceTube's View controller button toggles the same window.
             Xbox (Xemu) turns true fullscreen on by itself when a game starts and off
             when Xemu closes, unless its emulators.json entry sets start_fullscreen
             to false.

Mouse on the Emulators and Games screens (all modes): a drawn white pointer moves
with the mouse and hides after 4 s without movement. Hold the pointer on a side
card for a moment: it jumps to the middle with the pink glow. Keep the pointer at
the side and the cards cycle; move the pointer to the middle over the card you
want, then left click it to open it (open a game, start ViceTube, or open the game
list). Left click a side card to choose it. The Back side button (button 4) goes
back, like B. Speed uses mouse-speed.txt / PS2VI_MOUSE_SPEED, like ViceTube.
"""
import ctypes
import glob
import hashlib
import json
import math
import os
import random
import re
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from ctypes import wintypes

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont

try:
    import cv2
except Exception:
    cv2 = None

try:
    from youtube_app import (YoutubeApp, youtube_tools, RealInput as _MouseInput,
                             mouse_cursor_sprite, blend_cursor as _blend_cursor)
except Exception as _yt_exc:
    YoutubeApp = None
    youtube_tools = None
    _MouseInput = None
    mouse_cursor_sprite = None
    _blend_cursor = None
    _YT_IMPORT_ERROR = _yt_exc

W, H = 1920, 1080
# The arcade layout is drawn on a 1920x1080 canvas, then scaled to OUT_W x OUT_H: the game's
# current output resolution (1080p, 1440p or 4K). Emulators use lower internal resolutions
# and windows to save VRAM; the TV scales the picture to fit the screen.
OUT_W, OUT_H = W, H
EMU_W, EMU_H = 2560, 1440
CAP_W, CAP_H = EMU_W, EMU_H
MAX_OUT_W, MAX_OUT_H = 3840, 2160
ARCADE_Y = 774
SEL_H, OTHER_H, GAP = 566, 408, 96
CENTER_X = W // 2

HERE = os.path.dirname(os.path.abspath(__file__))
PS2VI_DIR = os.path.dirname(HERE)
EXE_DIR = os.path.dirname(PS2VI_DIR)
GAME_ROOT = EXE_DIR
if (os.path.basename(EXE_DIR).lower() == "bin"
        and os.path.exists(os.path.join(EXE_DIR, "larp.exe"))):
    GAME_ROOT = os.path.dirname(EXE_DIR)
CONFIG_FILE = os.path.join(HERE, "emulators.json")
SETTINGS_FILE = os.path.join(HERE, "settings.json")
MARKER_FILE = os.path.join(PS2VI_DIR, "arcade-running.on")
LIVE_FILE = os.environ.get("PS2VI_LIVE_FILE", os.path.join(PS2VI_DIR, "tv-live.rgba"))
MUSIC_FILE = os.environ.get("PS2_ARCADE_MUSIC", os.path.join(HERE, "arcade-music.mp3"))
MUSIC_VOLUME = 550        # 0..1000
BG_FILE = os.environ.get("PS2_ARCADE_BG", os.path.join(HERE, "arcade-bg.png"))   # image or video
BG_DIM = 0.42             # video brightness under the arcade UI (1.0 = unchanged)
_DIM_LUT = np.array([int(i * BG_DIM) for i in range(256)], np.uint8)
GAME_SHADOW_CONTRAST = 0.35  # emulator games: deepen shadows and midtones, keep highlights clean
ARCADE_BRIGHTNESS = 1.6    # arcade pictures: smooth brightness with no highlight clipping
_x = np.arange(256, dtype=np.float32) / 255.0
_ARCADE_LUT = np.clip(255.0 * (1.0 - np.power(1.0 - _x, ARCADE_BRIGHTNESS)), 0, 255).astype(np.uint8)
_ARCADE_LUT4 = np.stack([_ARCADE_LUT, _ARCADE_LUT, _ARCADE_LUT, np.arange(256, dtype=np.uint8)], axis=1).reshape(256, 1, 4)
_GAME_LUT = np.clip(255.0 * (_x - GAME_SHADOW_CONTRAST * _x * np.power(1.0 - _x, 3.0)), 0, 255).astype(np.uint8)
_GAME_LUT4 = np.stack([_GAME_LUT, _GAME_LUT, _GAME_LUT, np.arange(256, dtype=np.uint8)], axis=1).reshape(256, 1, 4)
AUTOSAVE_DIR = os.path.join(HERE, "autosaves")

SHM_NAME = "Local\\PS2VI-TV"
SHM_MAGIC = 0x54563250
SHM_HEADER = 64
DEFAULT_ARCADE_VK = 0x76  # F7
FULLSCREEN_KEY = "F11"
FULLSCREEN_VK = 0x7A  # F11
NEON_PINK = (255, 45, 170)
MOUSE_IDLE_SECONDS = 4.0
HOVER_SELECT_DELAY = 0.35

# Default layout if emulators.json is missing. The installer writes the real paths.
ARCADE_DIR = os.environ.get(
    "JASONS_ARCADE_DIR",
    os.path.join(os.path.dirname(GAME_ROOT), "Jasons Arcade"),
)
_PS2TV_EXE = os.path.join(ARCADE_DIR, "Emulators", "PS2TV", "pcsx2-qt.exe")
_PS2_IS_TV = os.path.exists(_PS2TV_EXE)
DEFAULT_EMULATORS = [
    {
        "name": "PS2",
        "exe": _PS2TV_EXE if _PS2_IS_TV else os.path.join(ARCADE_DIR, "Emulators", "PCSX2", "pcsx2-qt.exe"),
        "roms": os.path.join(ARCADE_DIR, "ROMS", "PS2"),
        "covers": os.path.join(ARCADE_DIR, "Covers", "PS2"),
        "kind": "tv" if _PS2_IS_TV else "window",
        "pcsx2": not _PS2_IS_TV,
        "exts": [".iso", ".chd", ".img", ".bin"],
        "cover_url": "https://raw.githubusercontent.com/xlenore/ps2-covers/main/covers/3d/{serial}.png",
        "icon": "ps2-icon.png",
    },
    {
        "name": "Xbox",
        "exe": os.path.join(ARCADE_DIR, "Emulators", "Xemu", "xemu.exe"),
        "roms": os.path.join(ARCADE_DIR, "ROMS", "Xbox"),
        "covers": os.path.join(ARCADE_DIR, "Covers", "Xbox"),
        "kind": "window",
        "exts": [".iso", ".xiso"],
        "args": ["-dvd_path", "{game}"],
        "cover_url": "https://raw.githubusercontent.com/libretro-thumbnails/Microsoft_-_Xbox/master/Named_Boxarts/{title}.png",
        "cover_vgs": "xbox",
        "icon": "xbox-icon.png",
    },
    {
        "name": "Nintendo 64",
        "exe": os.path.join(ARCADE_DIR, "Emulators", "Project64", "Project64.exe"),
        "roms": os.path.join(ARCADE_DIR, "ROMS", "N64"),
        "covers": os.path.join(ARCADE_DIR, "Covers", "N64"),
        "kind": "window",
        "exts": [".z64", ".n64", ".v64"],
        "args": ["{game}"],
        "auto_crop": True,
        "cover_url": "https://raw.githubusercontent.com/HarryTheTurtle/RetroArch-Nintendo-64-USA-Box-Art/master/Nintendo - Nintendo 64/Named_Boxarts/{title}.png",
        "icon": "n64-icon.png",
    },
]

# XInput button bits
UP, DOWN, LEFT, RIGHT = 0x0001, 0x0002, 0x0004, 0x0008
L3, R3, LB, RB = 0x0040, 0x0080, 0x0100, 0x0200
A, B, X_BTN, Y = 0x1000, 0x2000, 0x4000, 0x8000
LEAVE_COMBO = LB | RB | L3 | R3

REFRESH_MS = 900          # re-send the arcade frame so the TV mod keeps the game pad held
COMBO_HOLD_MS = 2000
BACK_HOLD_MS = 1000       # LT + Down: back to the arcade
EXIT_TIMEOUT_S = 10.0


# ---------------------------------------------------------------- fonts

FONT_DIR = os.path.join(
    os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows",
    "Fonts",
)


def font(kind, size):
    names = {
        "bold": ["segoeuib.ttf", "arialbd.ttf"],
        "regular": ["segoeui.ttf", "arial.ttf"],
        "light": ["segoeuil.ttf", "segoeui.ttf", "arial.ttf"],
    }
    for name in names.get(kind, names["regular"]):
        path = os.path.join(FONT_DIR, name)
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()


# ---------------------------------------------------------------- emulators and games


def load_emulators(log):
    data = None
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as exc:
            log("could not read emulators.json: {}".format(exc))
    if not data or not isinstance(data.get("emulators"), list):
        data = {"emulators": DEFAULT_EMULATORS}
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            log("wrote a new emulators.json")
        except Exception as exc:
            log("could not write emulators.json: {}".format(exc))
    emus = []
    for item in data["emulators"]:
        if not isinstance(item, dict) or not item.get("name") or not item.get("exe"):
            continue
        emu = dict(item)
        emu.setdefault("kind", "window")
        emu.setdefault("exts", [".iso"])
        emu.setdefault("covers", "")
        for key in ("exe", "roms", "covers", "cwd"):
            if emu.get(key):
                emu[key] = os.path.expandvars(os.path.expanduser(emu[key]))
        if isinstance(emu.get("sstates"), list):
            emu["sstates"] = [
                os.path.expandvars(os.path.expanduser(d)) if isinstance(d, str) and d else d
                for d in emu["sstates"]
            ]
        emus.append(emu)
    if youtube_tools is not None:
        try:
            if youtube_tools(log):
                emus.append({
                    "name": "ViceTube",
                    "exe": "youtube",
                    "kind": "youtube",
                    "icon": "youtube-icon.png",
                    "subtitle": "ViceTube",
                    "action_hint": "A Opens ViceTube",
                    "count": 0,
                })
        except Exception as exc:
            log("ViceTube tile disabled: {}".format(exc))
    return emus


# ---------------------------------------------------------------- resolution and game settings


def parse_resolution(value):
    m = re.match(r"^\s*(\d{3,5})\s*[xX]\s*(\d{3,5})\s*$", str(value or ""))
    if not m:
        return None
    w, h = int(m.group(1)), int(m.group(2))
    if not (640 <= w <= MAX_OUT_W and 360 <= h <= MAX_OUT_H):
        return None
    if w * h > MAX_OUT_W * MAX_OUT_H:
        return None
    return (w & ~1, h & ~1)


def read_settings_ini_resolution(path):
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            section = ""
            for line in f:
                s = line.strip()
                if s.startswith("[") and s.endswith("]"):
                    section = s[1:-1].strip().lower()
                    continue
                if section != "picture":
                    continue
                m = re.match(r"^resolution\s*=\s*(.+?)\s*$", s, re.I)
                if m:
                    res = parse_resolution(m.group(1))
                    if res:
                        return res
    except Exception:
        pass
    return None


def find_game_resolution(log):
    """The game's output size from the compatibility layer's settings, or the active screen as a fallback."""
    for name in ("GAME_RESOLUTION", "LARP_RESOLUTION", "VODKA_RESOLUTION"):
        value = os.environ.get(name)
        res = parse_resolution(value) if value else None
        if res:
            log("resolution {} from {}".format("x".join(map(str, res)), name))
            return res
        if value:
            log("ignoring invalid {}={}".format(name, value))

    patterns = [
        os.path.join(GAME_ROOT, "data", "*", "settings.ini"),
        os.path.join(GAME_ROOT, "data", "settings.ini"),
    ]
    for env_name in ("LOCALAPPDATA", "APPDATA"):
        base = os.environ.get(env_name)
        if base:
            patterns.append(os.path.join(base, "larp", "data", "*", "settings.ini"))
            patterns.append(os.path.join(base, "Larp", "data", "*", "settings.ini"))
    files = []
    for pattern in patterns:
        files.extend(glob.glob(pattern))
    unique = []
    seen = set()
    for path in files:
        key = os.path.normcase(os.path.abspath(path))
        if key in seen:
            continue
        seen.add(key)
        try:
            unique.append((os.path.getmtime(path), path))
        except OSError:
            pass
    unique.sort(reverse=True)
    for _, path in unique:
        res = read_settings_ini_resolution(path)
        if res:
            log("resolution {} from {}".format("x".join(map(str, res)), path))
            return res

    try:
        w = int(_user32.GetSystemMetrics(0))
        h = int(_user32.GetSystemMetrics(1))
        res = parse_resolution("{}x{}".format(w, h))
        if res:
            log("resolution {} from the desktop (no game settings file found)".format(
                "x".join(map(str, res))))
            return res
    except Exception:
        pass
    log("could not detect the game resolution; using 1920x1080")
    return (1920, 1080)


def set_ini_section_values(path, section, values, log):
    """Set keys in one INI section, keeping every other line. Returns True when the file changed."""
    if not path or not os.path.isfile(path):
        return False
    try:
        with open(path, "r", encoding="utf-8", errors="ignore", newline="") as f:
            text = f.read()
        newline = "\r\n" if "\r\n" in text else "\n"
        lines = re.split(r"\r?\n", text)
        start = None
        end = len(lines)
        for i, line in enumerate(lines):
            s = line.strip()
            if s.startswith("[") and s.endswith("]"):
                if start is not None:
                    end = i
                    break
                if s[1:-1].strip().lower() == section.lower():
                    start = i
        if start is None:
            while lines and lines[-1] == "":
                lines.pop()
            if lines:
                lines.append("")
            lines.append("[" + section + "]")
            start = len(lines) - 1
            end = len(lines)
        # Section body ends before blank lines at the end of the section.
        insert_at = end
        while insert_at > start + 1 and lines[insert_at - 1].strip() == "":
            insert_at -= 1
        remaining = dict(values)
        for i in range(start + 1, end):
            for key in list(remaining.keys()):
                mm = re.match(r"^(\s*)" + re.escape(key) + r"(\s*=\s*)", lines[i], re.I)
                if mm:
                    lines[i] = mm.group(1) + key + mm.group(2) + str(remaining.pop(key))
                    break
        for key, value in remaining.items():
            lines.insert(insert_at, key + "=" + str(value))
            insert_at += 1
            end += 1
        new_text = newline.join(lines)
        if new_text == text:
            return False
        tmp = path + ".jasons-tmp"
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(new_text)
        os.replace(tmp, path)
        return True
    except Exception as exc:
        log("could not update {}: {}".format(path, exc))
        return False


def find_official_pcsx2(emu, emulators=None):
    """Return the official PCSX2 executable, even when the arcade data folder is not the default."""
    candidates = []
    if isinstance(emu, dict) and emu.get("pcsx2_exe"):
        candidates.append(emu.get("pcsx2_exe"))
    if emulators:
        for other in emulators:
            if not isinstance(other, dict) or other is emu:
                continue
            if (other.get("name") or "").strip().lower() != "ps2":
                continue
            if other.get("kind") == "tv":
                continue
            if other.get("exe"):
                candidates.append(other.get("exe"))
    exe = emu.get("exe") if isinstance(emu, dict) else ""
    if exe:
        emu_dir = os.path.dirname(exe)
        candidates.append(os.path.join(os.path.dirname(emu_dir), "PCSX2", "pcsx2-qt.exe"))
        candidates.append(os.path.join(emu_dir, "PCSX2", "pcsx2-qt.exe"))
    candidates.append(os.path.join(ARCADE_DIR, "Emulators", "PCSX2", "pcsx2-qt.exe"))
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def _first_file(paths):
    for p in paths:
        if p and os.path.isfile(p):
            return p
    return None


def _default_documents():
    home = os.path.expanduser("~")
    dirs = []
    for sub in ("OneDrive/Documents", "OneDrive/Dokumente", "Documents"):
        d = os.path.join(home, *sub.split("/"))
        if os.path.isdir(d) and d not in dirs:
            dirs.append(d)
    docs = os.path.join(home, "Documents")
    if docs not in dirs:
        dirs.append(docs)
    return dirs


def _dolphin_user_dir(emu=None):
    candidates = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        candidates.append(os.path.join(appdata, "Dolphin Emulator"))
    exe = (emu or {}).get("exe") or ""
    if exe:
        candidates.append(os.path.join(os.path.dirname(exe), "User"))
    for d in _default_documents():
        candidates.append(os.path.join(d, "Dolphin Emulator"))
    for c in candidates:
        if os.path.isfile(os.path.join(c, "Config", "Dolphin.ini")):
            return c
    for c in candidates:
        if os.path.isdir(c):
            return c
    return candidates[0]


def _pcsx2_ini_path(emu):
    exe = emu.get("exe") or ""
    emu_dir = os.path.dirname(exe)
    candidates = [
        os.path.join(emu_dir, "inis", "PCSX2.ini"),
        os.path.join(os.path.dirname(emu_dir), "inis", "PCSX2.ini"),
    ]
    for d in _default_documents():
        candidates.append(os.path.join(d, "PCSX2", "inis", "PCSX2.ini"))
    return _first_file(candidates) or candidates[0]


def _xemu_toml_path(emu):
    exe = emu.get("exe") or ""
    emu_dir = os.path.dirname(exe)
    candidates = [os.path.join(emu_dir, "xemu.toml")]
    appdata = os.environ.get("APPDATA")
    if appdata:
        candidates.append(os.path.join(appdata, "xemu", "xemu", "xemu.toml"))
    return _first_file(candidates) or candidates[-1]


def apply_emulator_resolution(emu, width, height, log):
    """Set emulator render/window sizes to save VRAM; the TV scales the picture."""
    target_w, target_h = EMU_W, EMU_H
    exe = emu.get("exe") or ""
    emu_dir = os.path.dirname(exe)
    name = (emu.get("name") or "").lower()
    exe_name = os.path.basename(exe).lower()
    try:
        if emu.get("pcsx2") or exe_name.startswith("pcsx2") or "ps2" in name:
            ini = _pcsx2_ini_path(emu)
            mult = 3  # 3x native = 1080p internal
            if set_ini_section_values(ini, "EmuCore/GS", {
                "UpscaleMultiplier": mult,
                "upscale_multiplier": mult,
            }, log):
                log("PCSX2 set to 1080p (upscale {}x) in {}".format(mult, ini))
        elif exe_name == "xemu.exe":
            toml = _xemu_toml_path(emu)
            if set_ini_section_values(toml, "display.quality", {"surface_scale": 2}, log):
                log("Xemu internal resolution set to 1280x960 (surface_scale 2) in {}".format(toml))
            if set_ini_section_values(toml, "display.window", {
                "startup_size": "'2560x1440'",
                "last_width": target_w,
                "last_height": target_h,
            }, log):
                log("Xemu window set to 2560x1440 in {}".format(toml))
        elif exe_name == "project64.exe":
            p64_w, p64_h = 1920, 1080
            glide = os.path.join(emu_dir, "Plugin", "GFX", "GLideN64", "GLideN64.ini")
            if set_ini_section_values(glide, "User", {
                "video\\windowedWidth": p64_w,
                "video\\windowedHeight": p64_h,
                "video\\fullscreenWidth": p64_w,
                "video\\fullscreenHeight": p64_h,
            }, log):
                log("Project64 window set to 1920x1080 in {}".format(glide))
            cfg = os.path.join(emu_dir, "Config", "Project64.cfg")
            if set_ini_section_values(cfg, "Rom Browser", {
                "Left": 0, "Top": 0, "Width": p64_w, "Height": p64_h,
            }, log):
                log("Project64 browser set to 1920x1080 in {}".format(cfg))
        elif exe_name == "dolphin.exe":
            user_dir = _dolphin_user_dir(emu)
            gfx = os.path.join(user_dir, "Config", "GFX.ini")
            dolphin_ini = os.path.join(user_dir, "Config", "Dolphin.ini")
            if set_ini_section_values(gfx, "Settings", {"InternalResolution": 3}, log):
                log("Dolphin internal resolution set to 1080p in {}".format(gfx))
            if set_ini_section_values(dolphin_ini, "Display", {
                "Fullscreen": "False",
                "RenderWindowWidth": target_w,
                "RenderWindowHeight": target_h,
                "RenderWindowAutoSize": "False",
            }, log):
                log("Dolphin window set to 2560x1440 in {}".format(dolphin_ini))
            if set_ini_section_values(dolphin_ini, "General", {"HotkeysRequireFocus": "False"}, log):
                log("Dolphin hotkeys set to work without focus in {}".format(dolphin_ini))
            if set_ini_section_values(dolphin_ini, "Interface", {"ConfirmStop": "False"}, log):
                log("Dolphin exit confirmation turned off in {}".format(dolphin_ini))
    except Exception as exc:
        log("could not update emulator resolution: {}".format(exc))


def load_settings(log):
    data = {"keyboard_mouse": False, "arcade_key": "F7", "arcade_key_vk": DEFAULT_ARCADE_VK,
            "game_exe": "", "game_root": ""}
    if os.path.isfile(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                data.update(loaded)
        except Exception as exc:
            log("could not read settings.json: {}".format(exc))
    if os.environ.get("PS2VI_KEYBOARD_MOUSE"):
        data["keyboard_mouse"] = os.environ["PS2VI_KEYBOARD_MOUSE"].strip().lower() in ("1", "true", "yes", "on")
    key_path = os.path.join(PS2VI_DIR, "Arcade-Key.txt")
    if os.path.isfile(key_path):
        try:
            with open(key_path, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    s = line.strip()
                    if not s or s.startswith("#") or s.startswith(";"):
                        continue
                    token = s.split()[0]
                    vk = int(token, 0)
                    if 1 <= vk <= 254:
                        data["arcade_key_vk"] = vk
                    break
        except Exception as exc:
            log("could not read Arcade-Key.txt: {}".format(exc))
    if os.environ.get("PS2VI_ARCADE_KEY"):
        try:
            vk = int(os.environ["PS2VI_ARCADE_KEY"], 0)
            if 1 <= vk <= 254:
                data["arcade_key_vk"] = vk
        except Exception:
            pass
    try:
        vk = int(data.get("arcade_key_vk", DEFAULT_ARCADE_VK))
        data["arcade_key_vk"] = vk if 1 <= vk <= 254 else DEFAULT_ARCADE_VK
    except Exception:
        data["arcade_key_vk"] = DEFAULT_ARCADE_VK
    return data


ARCADE_KEY_CODES = {
    "back": 0x08, "tab": 0x09, "enter": 0x0D, "shift": 0x10, "escape": 0x1B,
    "space": 0x20, "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26,
    "right": 0x27, "down": 0x28, "a": 0x41, "d": 0x44, "s": 0x53, "w": 0x57,
}


def read_keyboard():
    return {name for name, vk in ARCADE_KEY_CODES.items() if key_down(vk)}


REGIONS = {
    "USA", "EUROPE", "JAPAN", "KOREA", "AUSTRALIA", "GERMANY", "FRANCE", "SPAIN", "ITALY",
    "NETHERLANDS", "BRAZIL", "CANADA", "WORLD", "ASIA", "CHINA", "TAIWAN", "UK", "ENGLAND",
    "RUSSIA", "SWEDEN", "NORWAY", "DENMARK", "FINLAND", "POLAND", "PORTUGAL", "MEXICO",
    "ARGENTINA", "NEW ZEALAND", "INDIA", "HONG KONG",
}


def game_stem(name):
    lower = name.lower()
    for suffix in (".xiso.iso", ".xiso", ".iso", ".chd", ".img", ".bin", ".gcm", ".rvz", ".cso", ".z64", ".n64", ".v64"):
        if lower.endswith(suffix):
            return name[: -len(suffix)]
    return os.path.splitext(name)[0]


def iso_serial(path):
    """Serial (for example SLUS-20062) from SYSTEM.CNF inside an ISO9660 disc image."""
    try:
        with open(path, "rb") as f:
            f.seek(16 * 2048)
            pvd = f.read(2048)
            if len(pvd) < 190 or pvd[1:6] != b"CD001":
                return None
            lba = struct.unpack_from("<I", pvd, 156 + 2)[0]
            size = struct.unpack_from("<I", pvd, 156 + 10)[0]
            f.seek(lba * 2048)
            data = f.read(min(size, 16384))
            i = 0
            while i < len(data):
                length = data[i]
                if length == 0:
                    i = ((i // 2048) + 1) * 2048
                    continue
                rec = data[i:i + length]
                name_len = rec[32]
                name = rec[33:33 + name_len].decode("ascii", "ignore").upper().split(";")[0]
                if name == "SYSTEM.CNF":
                    elba = struct.unpack_from("<I", rec, 2)[0]
                    esize = struct.unpack_from("<I", rec, 10)[0]
                    f.seek(elba * 2048)
                    text = f.read(min(esize, 4096)).decode("ascii", "ignore")
                    m = re.search(r"BOOT2\s*=\s*cdrom0:\\?([A-Z]{4})[_-]?(\d{3})\.?(\d{2})", text)
                    if m:
                        return "{}-{}{}".format(m.group(1), m.group(2), m.group(3))
                i += length
    except Exception:
        return None
    return None


def dolphin_serial(path, emu=None):
    """Six-character GameCube/Wii game ID (for example SMNE01) from a disc image."""
    try:
        with open(path, "rb") as f:
            for offset in (0, 0x200):
                f.seek(offset)
                head = f.read(0x40)
                if len(head) >= 0x30 and head[6] == 0:
                    gid = head[:6].decode("ascii", "ignore")
                    title = head[0x20:0x30].split(b"\x00")[0]
                    if (re.match(r"^[A-Z0-9]{6}$", gid) and gid[3].isalpha()
                            and title and all(32 <= b < 127 for b in title)):
                        return gid
    except Exception:
        pass
    exe = (emu or {}).get("exe") or ""
    tool = os.path.join(os.path.dirname(exe), "DolphinTool.exe") if exe else ""
    if tool and os.path.exists(tool):
        try:
            out = subprocess.check_output(
                [tool, "header", "-i", path, "-j"], timeout=10,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            data = json.loads(out.decode("utf-8", "ignore"))
            gid = str(data.get("game_id") or "").strip().upper()
            if re.match(r"^[A-Z0-9]{6}$", gid):
                return gid
        except Exception:
            pass
    return None


def find_games(emu):
    games = []
    if emu.get("kind") == "youtube":
        return games
    roms = emu.get("roms") or ""
    if not os.path.isdir(roms):
        return games
    exts = tuple(e.lower() for e in emu.get("exts") or [".iso"])
    for name in sorted(os.listdir(roms), key=str.lower):
        path = os.path.join(roms, name)
        if not os.path.isfile(path) or not name.lower().endswith(exts):
            continue
        stem = game_stem(name)
        groups = re.findall(r"\(([^)]+)\)", stem)
        region = next((g for g in groups if g.upper() in REGIONS), groups[0] if groups else "")
        title = re.sub(r"\s*\([^)]*\)", "", stem).strip() or stem
        lower = name.lower()
        if lower.endswith((".iso", ".img")):
            serial = iso_serial(path)
            if not serial:
                serial = dolphin_serial(path, emu)
        elif lower.endswith((".gcm", ".wbfs", ".ciso", ".rvz", ".wia", ".gcz")):
            serial = dolphin_serial(path, emu)
        else:
            serial = None
        games.append({
            "path": path, "stem": stem, "title": title, "region": region, "serial": serial,
            "covers": emu.get("covers") or "", "cover_url": emu.get("cover_url") or "",
            "cover_vgs": emu.get("cover_vgs") or "",
        })
    return games


def sstate_dirs_for(emu=None):
    dirs = []
    if emu:
        for d in emu.get("sstates") or []:
            if isinstance(d, str) and d:
                dirs.append(os.path.expandvars(os.path.expanduser(d)))
        exe = emu.get("exe")
        if exe:
            dirs.append(os.path.join(os.path.dirname(exe), "sstates"))
    seen = set()
    return [d for d in dirs if not (d.lower() in seen or seen.add(d.lower()))]


def _emu_exe_name(emu):
    return os.path.basename(str((emu or {}).get("exe") or "")).lower()


def autosave_kind(emu):
    exe = _emu_exe_name(emu)
    if exe == "dolphin.exe":
        return "dolphin"
    if exe == "project64.exe":
        return "project64"
    if exe == "xemu.exe":
        return "xemu"
    return None


def _game_key(game):
    raw = os.path.normcase(os.path.abspath(game.get("path") or ""))
    return hashlib.sha1(raw.encode("utf-8", "ignore")).hexdigest()[:16]


def autosave_marker_path(emu, game):
    kind = autosave_kind(emu)
    if not kind or not game:
        return None
    return os.path.join(AUTOSAVE_DIR, "{}-{}.json".format(kind, _game_key(game)))


def dolphin_state_path(emu, game):
    serial = (game.get("serial") or "").strip().upper()
    if not serial and game.get("path"):
        serial = (dolphin_serial(game.get("path"), emu) or "").upper()
    if not serial:
        return None
    return os.path.join(_dolphin_user_dir(emu), "StateSaves", serial + ".s01")


def project64_save_dir(emu):
    exe = (emu or {}).get("exe") or ""
    if not exe:
        return ""
    return os.path.join(os.path.dirname(exe), "Save")


def project64_state_files(emu):
    out = []
    d = project64_save_dir(emu)
    if d and os.path.isdir(d):
        for root, _dirs, names in os.walk(d):
            for n in names:
                low = n.lower()
                if ".pj" in low and (low.endswith(".zip") or low.endswith(".pj") or low.endswith(".pj0") or low.endswith(".pj1")):
                    out.append(os.path.join(root, n))
    return out


_XEMU_PENDING_SNAPSHOTS = {}


def xemu_snapshot_name(emu, game):
    # Unique per save: overwriting an existing Xemu snapshot name in place can
    # make the next load restore stale disk/snapshot data.
    return "ps2vi_{}_{}".format(_game_key(game)[:12], int(time.time() * 1000))


def read_autosave(emu, game):
    kind = autosave_kind(emu)
    if not kind or not game:
        return None
    if kind == "dolphin":
        p = dolphin_state_path(emu, game)
        if p and os.path.isfile(p):
            return {"kind": kind, "state": p, "game": game.get("path")}
        return None
    marker = autosave_marker_path(emu, game)
    if not marker or not os.path.isfile(marker):
        return None
    try:
        with open(marker, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    if kind == "project64":
        state = data.get("state")
        if state and os.path.isfile(state):
            return data
        return None
    if kind == "xemu":
        return data if data.get("snapshot") else None
    return data


def write_autosave_marker(emu, game, **fields):
    marker = autosave_marker_path(emu, game)
    if not marker:
        return False
    data = {"kind": autosave_kind(emu), "game": game.get("path"), "time": int(time.time())}
    data.update(fields)
    try:
        os.makedirs(os.path.dirname(marker), exist_ok=True)
        tmp = marker + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, marker)
        return True
    except Exception as exc:
        _LOG("could not write autosave marker: {}".format(exc))
        return False


def resume_state(game, emu=None):
    if emu is not None:
        kind = autosave_kind(emu)
        if kind == "dolphin":
            data = read_autosave(emu, game)
            return data.get("state") if data else None
        if kind == "xemu":
            data = read_autosave(emu, game)
            return data.get("snapshot") if data else None
        if kind == "project64":
            data = read_autosave(emu, game)
            return (data.get("state") or "project64") if data else None
    serial = game.get("serial")
    if not serial:
        return None
    newest = None
    for d in sstate_dirs_for(emu):
        if not os.path.isdir(d):
            continue
        for p in glob.glob(os.path.join(d, serial + "*.resume.p2s")):
            try:
                mt = os.path.getmtime(p)
            except OSError:
                continue
            if newest is None or mt > newest[0]:
                newest = (mt, p)
    return newest[1] if newest else None


def _main_window_for_pid(pid, prefer_text=None):
    best = None
    for hwnd, w, h in windows_of(pid, visible_only=False):
        if w < 160 or h < 120:
            continue
        cls, title = window_names(hwnd)
        if not title.strip() or title.startswith("_q_") or cls.startswith("_q_"):
            continue
        score = w * h
        if prefer_text and prefer_text in title.lower():
            score += 10 ** 9
        if best is None or score > best[0]:
            best = (score, hwnd, cls, title)
    if best is None:
        return None, "", ""
    return best[1], best[2], best[3]


def _post_key(hwnd, vk, scan=0):
    down = 1 | (scan << 16)
    up = down | (1 << 30) | (1 << 31)
    _user32.PostMessageW(hwnd, 0x0100, vk, down)
    time.sleep(0.05)
    _user32.PostMessageW(hwnd, 0x0101, vk, up)


def _tap_key(vk, scan=0, shift=False):
    if shift:
        _user32.keybd_event(0x10, 0x2A, 0, 0)
        time.sleep(0.03)
    _user32.keybd_event(vk, scan, 0, 0)
    time.sleep(0.08)
    _user32.keybd_event(vk, scan, 2, 0)
    if shift:
        time.sleep(0.03)
        _user32.keybd_event(0x10, 0x2A, 2, 0)


def _project64_game_state(pid):
    hwnd, cls, title = _main_window_for_pid(pid, prefer_text="project64")
    return hwnd, cls, title, (" - " in title)


def _resume_project64_worker(proc, log):
    deadline = time.time() + 30.0
    while time.time() < deadline:
        if proc.poll() is not None:
            return
        hwnd, cls, title, running = _project64_game_state(proc.pid)
        if hwnd and running:
            time.sleep(1.0)
            _post_key(hwnd, 0x76, 0x41)  # F7
            log("Project64 resume: sent F7 to '{}'".format(title))
            return
        time.sleep(0.15)
    log("Project64 resume: game window did not appear")


def _project64_save_before_close(proc, emu, log):
    hwnd, cls, title, running = _project64_game_state(proc.pid)
    if not hwnd:
        log("Project64 autosave: no main window")
        return None
    if not running:
        log("Project64 autosave: no game running (title '{}')".format(title))
        return None
    before = {}
    for p in project64_state_files(emu):
        try:
            before[p] = (os.path.getmtime(p), os.path.getsize(p))
        except OSError:
            pass
    _post_key(hwnd, 0x74, 0x3F)  # F5
    log("Project64 autosave: sent F5 to '{}'".format(title))
    deadline = time.time() + 4.0
    while time.time() < deadline:
        time.sleep(0.2)
        for p in project64_state_files(emu):
            try:
                cur = (os.path.getmtime(p), os.path.getsize(p))
            except OSError:
                continue
            if before.get(p) != cur:
                return p
    return None


def _dolphin_save_before_close(proc, emu, game, log):
    state_path = dolphin_state_path(emu, game)
    hwnd, cls, title = _main_window_for_pid(proc.pid, prefer_text="dolphin")
    old = None
    if state_path:
        try:
            old = (os.path.getmtime(state_path), os.path.getsize(state_path))
        except OSError:
            pass
    if hwnd:
        force_foreground(hwnd)
        time.sleep(0.15)
    _tap_key(0x70, 0x3B, shift=True)  # Shift+F1
    log("Dolphin autosave: sent Shift+F1 ({})".format(state_path or "no game id"))
    if not state_path:
        return None
    deadline = time.time() + 5.0
    while time.time() < deadline:
        time.sleep(0.2)
        try:
            cur = (os.path.getmtime(state_path), os.path.getsize(state_path))
        except OSError:
            continue
        if old is None or cur != old:
            return state_path
    return None


def _xemu_prepare_env(emu, game, use_resume, env):
    snapshot = xemu_snapshot_name(emu, game)
    marker = autosave_marker_path(emu, game)
    status = marker + ".status" if marker else None
    data = read_autosave(emu, game)
    old_snapshot = data.get("snapshot") if data else None
    env["PS2VI_TV_SNAPSHOT_SAVE"] = snapshot
    env.pop("PS2VI_TV_SNAPSHOT_LOAD", None)
    env.pop("PS2VI_TV_SNAPSHOT_DELETE", None)
    if marker:
        _XEMU_PENDING_SNAPSHOTS[marker] = snapshot
    if old_snapshot and old_snapshot != snapshot:
        env["PS2VI_TV_SNAPSHOT_DELETE"] = old_snapshot
    if status:
        env["PS2VI_TV_SNAPSHOT_STATUS"] = status
        try:
            os.remove(status)
        except OSError:
            pass
    loaded = None
    if use_resume and old_snapshot:
        loaded = old_snapshot
        env["PS2VI_TV_SNAPSHOT_LOAD"] = loaded
    return snapshot, loaded


def _xemu_finish_autosave(emu, game, log):
    marker = autosave_marker_path(emu, game)
    if not marker:
        return
    status = marker + ".status"
    text = ""
    try:
        with open(status, "r", encoding="utf-8", errors="ignore") as f:
            text = f.read().strip()
    except Exception:
        pass
    try:
        os.remove(status)
    except Exception:
        pass
    snapshot = _XEMU_PENDING_SNAPSHOTS.pop(marker, None) or xemu_snapshot_name(emu, game)
    if text == "saved":
        write_autosave_marker(emu, game, snapshot=snapshot)
        log("Xemu autosave saved: {}".format(snapshot))
    else:
        log("Xemu autosave failed (status '{}')".format(text))


def _autosave_before_close(proc, emu, game, log):
    kind = autosave_kind(emu)
    if not kind or not game:
        return
    if kind == "project64":
        path = _project64_save_before_close(proc, emu, log)
        if path:
            write_autosave_marker(emu, game, state=path)
            log("Project64 autosave saved: {}".format(path))
        else:
            log("Project64 autosave not saved")
    elif kind == "dolphin":
        path = _dolphin_save_before_close(proc, emu, game, log)
        if path:
            log("Dolphin autosave saved: {}".format(path))
        else:
            log("Dolphin autosave not saved")


# ---------------------------------------------------------------- pad / windows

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


try:
    _xinput = ctypes.WinDLL("xinput1_4.dll")
except OSError:
    _xinput = ctypes.WinDLL("xinput9_1_0.dll")


def pad():
    for i in range(4):
        st = XINPUT_STATE()
        if _xinput.XInputGetState(i, ctypes.byref(st)) == 0:
            return st.Gamepad
    return None


def dpad_move(pressed, held):
    """-1 for left, +1 for right, 0 for no move.

    A press counts only when the opposite direction is not held too. A worn or
    rocking d-pad can report left and right together; that must not move the
    cursor back and forth.
    """
    left, right = bool(held & LEFT), bool(held & RIGHT)
    if left and right:
        return 0
    if (pressed & LEFT) and not right:
        return -1
    if (pressed & RIGHT) and not left:
        return 1
    return 0


_user32 = ctypes.WinDLL("user32", use_last_error=True)
ENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

HWND_BOTTOM = 1
SWP_NOSIZE = 0x0001
SWP_NOACTIVATE = 0x0010
OFFSCREEN_X = -32000
OFFSCREEN_Y = -32000


HWND_TOPMOST = ctypes.c_void_p(-1)
_user32.SetWindowPos.argtypes = [
    wintypes.HWND, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
    ctypes.c_int, ctypes.c_int, ctypes.c_uint,
]
_user32.SetWindowPos.restype = wintypes.BOOL
_user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]


def key_down(vk):
    try:
        return bool(_user32.GetAsyncKeyState(int(vk)) & 0x8000)
    except Exception:
        return False


def force_foreground(hwnd):
    """Bring an emulator window in front so the keyboard and mouse reach it."""
    try:
        _user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        _user32.BringWindowToTop.argtypes = [wintypes.HWND]
        _user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        _user32.SetFocus.argtypes = [wintypes.HWND]
        _user32.GetForegroundWindow.restype = wintypes.HWND
        _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        _user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
        # A tap of Alt lets a background process take the foreground on Windows.
        _user32.keybd_event(0x12, 0, 0, 0)
        _user32.keybd_event(0x12, 0, 2, 0)
        fg = _user32.GetForegroundWindow()
        fg_tid = _user32.GetWindowThreadProcessId(fg, None) if fg else 0
        cur_tid = ctypes.windll.kernel32.GetCurrentThreadId()
        attached = False
        if fg_tid and fg_tid != cur_tid:
            attached = bool(_user32.AttachThreadInput(cur_tid, fg_tid, True))
        _user32.ShowWindow(hwnd, 5)  # SW_SHOW
        _user32.BringWindowToTop(hwnd)
        _user32.SetForegroundWindow(hwnd)
        _user32.SetFocus(hwnd)
        if attached:
            _user32.AttachThreadInput(cur_tid, fg_tid, False)
    except Exception:
        pass


def touch_marker(log=None):
    """Tell the TV mod that the arcade is running, so the keyboard key does not start another one."""
    try:
        with open(MARKER_FILE, "w", encoding="utf-8") as f:
            f.write(str(int(time.time())))
    except Exception as exc:
        if log:
            log("could not write arcade marker: {}".format(exc))


def windows_of(pid, visible_only=True):
    found = []

    def cb(hwnd, _):
        owner = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and (not visible_only or _user32.IsWindowVisible(hwnd)):
            rect = wintypes.RECT()
            _user32.GetWindowRect(hwnd, ctypes.byref(rect))
            found.append((hwnd, rect.right - rect.left, rect.bottom - rect.top))
        return True

    _user32.EnumWindows(ENUMPROC(cb), 0)
    return found


def window_names(hwnd):
    cls = ctypes.create_unicode_buffer(256)
    title = ctypes.create_unicode_buffer(256)
    _user32.GetClassNameW(hwnd, cls, 256)
    _user32.GetWindowTextW(hwnd, title, 256)
    return cls.value, title.value


def show_process_windows(pid):
    """Fallback: make a hidden or off-screen emulator window visible again."""
    try:
        for hwnd, w, h in windows_of(pid, visible_only=False):
            if w < 200 or h < 200:
                continue
            cls, title = window_names(hwnd)
            if not title.strip() or title.startswith("_q_") or cls.startswith("_q_"):
                continue
            _user32.SetWindowPos(hwnd, HWND_BOTTOM, 0, 0, 0, 0,
                                 SWP_NOSIZE | SWP_NOACTIVATE)
            _user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
    except Exception:
        pass


def close_process_windows(pid):
    """WM_CLOSE to every top-level window of the process, hidden ones included."""
    sent = [0]

    def cb(hwnd, _):
        owner = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid:
            _user32.PostMessageW(hwnd, 0x0010, 0, 0)
            sent[0] += 1
        return True

    _user32.EnumWindows(ENUMPROC(cb), 0)
    return sent[0]


CREATE_NO_WINDOW = 0x08000000


def _game_executables():
    candidates = [
        ("vodka.exe", os.path.join(GAME_ROOT, "vodka.exe")),
        ("larp.exe", os.path.join(GAME_ROOT, "larp.exe")),
        ("larp.exe", os.path.join(GAME_ROOT, "bin", "larp.exe")),
        ("larp.exe", os.path.join(EXE_DIR, "larp.exe")),
    ]
    names = []
    for name, path in candidates:
        if os.path.exists(path) and name not in names:
            names.append(name)
    return names or ["vodka.exe", "larp.exe"]


GAME_EXES = _game_executables()


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


def game_alive():
    """True while a game window is running. Uses a fast process snapshot (no tasklist process)."""
    try:
        targets = {name.lower() for name in GAME_EXES}
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
        kernel32.Process32FirstW.restype = wintypes.BOOL
        kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
        kernel32.Process32NextW.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        snap = kernel32.CreateToolhelp32Snapshot(0x00000002, 0)
        if not snap or snap == wintypes.HANDLE(-1).value:
            return True
        try:
            entry = _PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
            ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
            while ok:
                if entry.szExeFile.lower() in targets:
                    return True
                ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
        finally:
            kernel32.CloseHandle(snap)
        return False
    except Exception:
        return True


def single_instance():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    handle = kernel32.CreateMutexW(None, False, "Local\\PS2VI-Arcade")
    if not handle:
        return None
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        return None
    return handle


# ---------------------------------------------------------------- frame output


def write_live_data(data, width=None, height=None):
    width = width or OUT_W
    height = height or OUT_H
    os.makedirs(os.path.dirname(LIVE_FILE), exist_ok=True)
    tmp = LIVE_FILE + ".tmp"
    with open(tmp, "wb") as f:
        f.write(struct.pack("<II", width, height))
        f.write(data)
    os.replace(tmp, LIVE_FILE)


def write_live(img):
    write_live_data(img.tobytes(), img.width, img.height)


class FrameOut:
    """Sends pictures at the game's output size to the TV mod: shared memory first, file fallback."""

    def __init__(self, log, width=None, height=None):
        self.log = log
        self.seq = 0
        self.ptr = None
        self.handle = None
        self._view = None
        self.w = int(width or OUT_W)
        self.h = int(height or OUT_H)
        self.frame_bytes = self.w * self.h * 4
        self._k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._k32.CreateFileMappingW.restype = wintypes.HANDLE
        self._k32.CreateFileMappingW.argtypes = [
            wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.LPCWSTR,
        ]
        self._k32.MapViewOfFile.restype = ctypes.c_void_p
        self._k32.MapViewOfFile.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t,
        ]
        size = SHM_HEADER + self.frame_bytes
        self.handle = self._k32.CreateFileMappingW(wintypes.HANDLE(-1), None, 0x04, 0, size, SHM_NAME)
        if not self.handle:
            log("shared memory failed: {}".format(ctypes.get_last_error()))
            return
        self.ptr = self._k32.MapViewOfFile(self.handle, 0x000F001F, 0, 0, size)
        if not self.ptr:
            log("shared memory map failed: {}".format(ctypes.get_last_error()))
            return
        ctypes.memmove(self.ptr, struct.pack("<IIII", SHM_MAGIC, self.w, self.h, 0), 16)
        ctypes.memmove(self.ptr + 20, struct.pack("<I", 0), 4)
        self._view = np.ctypeslib.as_array(
            (ctypes.c_ubyte * self.frame_bytes).from_address(self.ptr + SHM_HEADER)
        ).reshape(self.h, self.w, 4)
        log("shared memory ready: Local\\PS2VI-TV ({}x{})".format(self.w, self.h))

    def prepare(self, img, game=False):
        """A picture at the TV output size as an RGBA array, with the brightness curve applied."""
        if img.mode != "RGBA":
            img = img.convert("RGBA")
        src = None
        if img.size != (self.w, self.h):
            if cv2 is not None:
                try:
                    src = cv2.resize(np.asarray(img), (self.w, self.h),
                                     interpolation=cv2.INTER_LINEAR)
                except Exception:
                    src = None
            if src is None:
                img = img.resize((self.w, self.h), Image.LANCZOS)
                src = np.asarray(img, np.uint8)
        else:
            src = np.asarray(img, np.uint8)
        lut4 = _GAME_LUT4 if game else _ARCADE_LUT4
        if cv2 is not None:
            try:
                return cv2.LUT(np.ascontiguousarray(src), lut4)
            except Exception:
                pass
        out_arr = np.empty_like(src)
        lut = _GAME_LUT if game else _ARCADE_LUT
        out_arr[..., :3] = lut[src[..., :3]]
        out_arr[..., 3] = src[..., 3]
        return out_arr

    def send_array(self, arr, write_file=False):
        """Send an RGBA array already at the TV output size (no resize or brightness pass)."""
        if arr.nbytes != self.frame_bytes or not arr.flags["C_CONTIGUOUS"]:
            return
        if self._view is not None:
            ctypes.memmove(self.ptr + 20, struct.pack("<I", 1), 4)
            try:
                ctypes.memmove(self.ptr + SHM_HEADER, arr.ctypes.data, self.frame_bytes)
                self.seq = (self.seq + 1) & 0xFFFFFFFF or 1
                ctypes.memmove(self.ptr + 12, struct.pack("<I", self.seq), 4)
            finally:
                ctypes.memmove(self.ptr + 20, struct.pack("<I", 0), 4)
        if write_file:
            write_live_data(arr.tobytes(), self.w, self.h)

    def send(self, img, write_file=False, game=False):
        self.send_array(self.prepare(img, game=game), write_file=write_file)

    def current_seq(self):
        if self.ptr is None:
            return None
        try:
            return ctypes.c_uint32.from_address(self.ptr + 12).value
        except Exception:
            return None

    def send_bgra(self, bgra, write_file=False):
        """Send a BGRA picture (any size), fitted to the TV with black bars if needed."""
        import cv2
        sh, sw = bgra.shape[:2]
        if sw != self.w or sh != self.h:
            scale = min(self.w / float(sw), self.h / float(sh))
            nw, nh = max(1, int(round(sw * scale))), max(1, int(round(sh * scale)))
            resized = cv2.resize(bgra, (nw, nh), interpolation=cv2.INTER_LINEAR)
            if nw != self.w or nh != self.h:
                canvas = np.zeros((self.h, self.w, 4), np.uint8)
                canvas[..., 3] = 255
                x0, y0 = (self.w - nw) // 2, (self.h - nh) // 2
                canvas[y0:y0 + nh, x0:x0 + nw] = resized
                bgra = canvas
            else:
                bgra = resized
        bgra = cv2.LUT(bgra, _GAME_LUT4)
        view = self._view
        if view is not None:
            ctypes.memmove(self.ptr + 20, struct.pack("<I", 1), 4)
            try:
                cv2.cvtColor(bgra, cv2.COLOR_BGRA2RGBA, dst=view)
                self.seq = (self.seq + 1) & 0xFFFFFFFF or 1
                ctypes.memmove(self.ptr + 12, struct.pack("<I", self.seq), 4)
            finally:
                ctypes.memmove(self.ptr + 20, struct.pack("<I", 0), 4)
        if write_file:
            rgba = view if view is not None else cv2.cvtColor(bgra, cv2.COLOR_BGRA2RGBA)
            write_live_data(np.ascontiguousarray(rgba).tobytes(), self.w, self.h)


class _WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT), ("style", wintypes.UINT),
        ("lpfnWndProc", ctypes.c_void_p), ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HANDLE),
        ("hIcon", wintypes.HANDLE), ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HANDLE), ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", wintypes.HANDLE),
    ]


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND), ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM), ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD), ("pt", wintypes.POINT),
    ]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD),
    ]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class _BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", _BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


class _PAINTSTRUCT(ctypes.Structure):
    _fields_ = [
        ("hdc", ctypes.c_void_p), ("fErase", wintypes.BOOL),
        ("rcPaint", wintypes.RECT), ("fRestore", wintypes.BOOL),
        ("fIncUpdate", wintypes.BOOL), ("rgbReserved", ctypes.c_ubyte * 32),
    ]


class FullscreenMirror:
    """Shows the live TV picture on the player's whole monitor (true fullscreen).

    The window is borderless, topmost, click-through and never takes focus, so an
    emulator keeps the keyboard/mouse and the game keeps the pad. F11 toggles it,
    and ViceTube's View button calls toggle() too. Frames come from the same
    Local\\PS2VI-TV shared memory that feeds the in-game TV picture.
    """

    def __init__(self, log):
        self.log = log
        self._lock = threading.Lock()
        self._active = False
        self._stop = threading.Event()
        self._hwnd = None
        self._class_name = ""
        self._wndproc = None
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        self._k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._timer = None
        self._mem_dc = None
        self._dib = None
        self._dib_old = None
        self._dib_view = None
        self._dib_size = None
        self._setup_api()
        self._thread = threading.Thread(target=self._run, name="arcade-fullscreen", daemon=True)
        self._thread.start()

    def _setup_api(self):
        u, g, k = self._user32, self._gdi32, self._k32
        u.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.DefWindowProcW.restype = ctypes.c_ssize_t
        u.BeginPaint.argtypes = [wintypes.HWND, ctypes.POINTER(_PAINTSTRUCT)]
        u.BeginPaint.restype = ctypes.c_void_p
        u.EndPaint.argtypes = [wintypes.HWND, ctypes.POINTER(_PAINTSTRUCT)]
        u.EndPaint.restype = wintypes.BOOL
        WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
                                     wintypes.WPARAM, wintypes.LPARAM)
        self._WNDPROC = WNDPROC

        def wndproc(hwnd, msg, wp, lp):
            if msg == 0x0084:  # WM_NCHITTEST: let clicks go to the window below
                return -1
            if msg == 0x000F:  # WM_PAINT: we draw straight to the window DC
                ps = _PAINTSTRUCT()
                hdc = u.BeginPaint(hwnd, ctypes.byref(ps))
                if hdc:
                    u.EndPaint(hwnd, ctypes.byref(ps))
                return 0
            return u.DefWindowProcW(hwnd, msg, wp, lp)

        self._wndproc = WNDPROC(wndproc)
        u.RegisterClassExW.argtypes = [ctypes.POINTER(_WNDCLASSEXW)]
        u.RegisterClassExW.restype = ctypes.c_ushort
        u.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HANDLE]
        u.UnregisterClassW.restype = wintypes.BOOL
        u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
                                      wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                                      ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HANDLE,
                                      wintypes.HANDLE, ctypes.c_void_p]
        u.CreateWindowExW.restype = wintypes.HWND
        u.DestroyWindow.argtypes = [wintypes.HWND]
        u.DestroyWindow.restype = wintypes.BOOL
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.ShowWindow.restype = wintypes.BOOL
        u.SetWindowPos.argtypes = [wintypes.HWND, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wintypes.UINT]
        u.SetWindowPos.restype = wintypes.BOOL
        u.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.DWORD,
                                                 ctypes.c_ubyte, wintypes.DWORD]
        u.SetLayeredWindowAttributes.restype = wintypes.BOOL
        u.PeekMessageW.argtypes = [ctypes.POINTER(_MSG), wintypes.HWND, wintypes.UINT,
                                   wintypes.UINT, wintypes.UINT]
        u.PeekMessageW.restype = wintypes.BOOL
        u.TranslateMessage.argtypes = [ctypes.POINTER(_MSG)]
        u.DispatchMessageW.argtypes = [ctypes.POINTER(_MSG)]
        u.DispatchMessageW.restype = ctypes.c_ssize_t
        u.GetAsyncKeyState.argtypes = [ctypes.c_int]
        u.GetAsyncKeyState.restype = ctypes.c_short
        u.GetForegroundWindow.restype = wintypes.HWND
        u.GetDesktopWindow.restype = wintypes.HWND
        u.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        u.MonitorFromWindow.restype = wintypes.HANDLE
        u.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MONITORINFO)]
        u.GetMonitorInfoW.restype = wintypes.BOOL
        u.GetSystemMetrics.argtypes = [ctypes.c_int]
        u.GetSystemMetrics.restype = ctypes.c_int
        u.GetDC.argtypes = [wintypes.HWND]
        u.GetDC.restype = ctypes.c_void_p
        u.ReleaseDC.argtypes = [wintypes.HWND, ctypes.c_void_p]
        u.ReleaseDC.restype = ctypes.c_int

        k.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        k.GetModuleHandleW.restype = wintypes.HANDLE
        k.OpenFileMappingW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        k.OpenFileMappingW.restype = wintypes.HANDLE
        k.MapViewOfFile.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD,
                                    wintypes.DWORD, ctypes.c_size_t]
        k.MapViewOfFile.restype = ctypes.c_void_p
        k.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
        k.UnmapViewOfFile.restype = wintypes.BOOL
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.CloseHandle.restype = wintypes.BOOL

        g.CreateSolidBrush.argtypes = [wintypes.DWORD]
        g.CreateSolidBrush.restype = wintypes.HANDLE
        g.DeleteObject.argtypes = [wintypes.HANDLE]
        g.DeleteObject.restype = wintypes.BOOL
        g.SetStretchBltMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
        g.SetStretchBltMode.restype = ctypes.c_int
        g.PatBlt.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, wintypes.DWORD]
        g.PatBlt.restype = wintypes.BOOL
        g.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
        g.CreateCompatibleDC.restype = ctypes.c_void_p
        g.DeleteDC.argtypes = [ctypes.c_void_p]
        g.DeleteDC.restype = wintypes.BOOL
        g.CreateDIBSection.argtypes = [ctypes.c_void_p, ctypes.POINTER(_BITMAPINFO),
                                       wintypes.UINT, ctypes.POINTER(ctypes.c_void_p),
                                       ctypes.c_void_p, wintypes.DWORD]
        g.CreateDIBSection.restype = ctypes.c_void_p
        g.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        g.SelectObject.restype = ctypes.c_void_p
        g.BitBlt.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                             wintypes.DWORD]
        g.BitBlt.restype = wintypes.BOOL
        g.StretchBlt.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, wintypes.DWORD]
        g.StretchBlt.restype = wintypes.BOOL

        k.CreateWaitableTimerExW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR,
                                             wintypes.DWORD, wintypes.DWORD]
        k.CreateWaitableTimerExW.restype = wintypes.HANDLE
        k.SetWaitableTimer.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_int64),
                                       wintypes.LONG, ctypes.c_void_p, ctypes.c_void_p,
                                       wintypes.BOOL]
        k.SetWaitableTimer.restype = wintypes.BOOL
        k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k.WaitForSingleObject.restype = wintypes.DWORD

    def is_active(self):
        with self._lock:
            return self._active

    def toggle(self):
        with self._lock:
            self._active = not self._active
            return self._active

    def set_active(self, on):
        with self._lock:
            self._active = bool(on)
            return self._active

    def close(self):
        self._stop.set()
        t = getattr(self, "_thread", None)
        if t is not None and t is not threading.current_thread():
            t.join(timeout=1.5)

    def _safe_log(self, msg):
        try:
            self.log(msg)
        except Exception:
            pass

    def _monitor_rect(self):
        u = self._user32
        fg = u.GetForegroundWindow() or u.GetDesktopWindow()
        mon = u.MonitorFromWindow(fg, 2)  # MONITOR_DEFAULTTONEAREST
        if mon:
            info = _MONITORINFO()
            info.cbSize = ctypes.sizeof(info)
            if u.GetMonitorInfoW(mon, ctypes.byref(info)):
                r = info.rcMonitor
                w, h = r.right - r.left, r.bottom - r.top
                if w >= 100 and h >= 100:
                    return [r.left, r.top, w, h]
        return [0, 0, max(100, u.GetSystemMetrics(0)), max(100, u.GetSystemMetrics(1))]

    def _wait(self, timer, ms):
        if timer:
            due = ctypes.c_int64(-int(ms) * 10000)
            if self._k32.SetWaitableTimer(timer, ctypes.byref(due), 0, None, None, 0):
                self._k32.WaitForSingleObject(timer, int(ms) + 50)
                return
        time.sleep(ms / 1000.0)

    def _free_surface(self):
        g = self._gdi32
        self._dib_view = None
        if self._mem_dc and self._dib:
            try:
                g.SelectObject(self._mem_dc, self._dib_old or None)
            except Exception:
                pass
        if self._dib:
            try:
                g.DeleteObject(self._dib)
            except Exception:
                pass
        if self._mem_dc:
            try:
                g.DeleteDC(self._mem_dc)
            except Exception:
                pass
        self._mem_dc = None
        self._dib = None
        self._dib_old = None
        self._dib_size = None

    def _ensure_surface(self, width, height):
        """A reusable memory bitmap in the frame size; return its BGRA view."""
        if self._dib_size == (width, height) and self._dib_view is not None:
            return self._dib_view
        g = self._gdi32
        self._free_surface()
        bmi = _BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height  # top-down rows
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0  # BI_RGB
        bmi.bmiHeader.biSizeImage = width * height * 4
        bits = ctypes.c_void_p()
        mem_dc = g.CreateCompatibleDC(None)
        if not mem_dc:
            return None
        dib = g.CreateDIBSection(None, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        if not dib or not bits.value:
            g.DeleteDC(mem_dc)
            return None
        old = g.SelectObject(mem_dc, dib)
        raw = (ctypes.c_ubyte * (width * height * 4)).from_address(bits.value)
        view = np.ctypeslib.as_array(raw).reshape(height, width, 4)
        self._mem_dc = mem_dc
        self._dib = dib
        self._dib_old = old
        self._dib_view = view
        self._dib_size = (width, height)
        return view

    def _run(self):
        u, g, k = self._user32, self._gdi32, self._k32
        hinst = None
        brush = None
        class_ok = False
        try:
            # A high-resolution waitable timer gives short waits without raising the
            # system-wide timer rate (timeBeginPeriod).
            timer = k.CreateWaitableTimerExW(None, None, 0x00000002, 0x1F0003)
            self._timer = timer or None
            hinst = k.GetModuleHandleW(None)
            self._class_name = "PS2VI-Fullscreen-{}".format(os.getpid())
            brush = g.CreateSolidBrush(0)
            wc = _WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(wc)
            wc.lpfnWndProc = ctypes.cast(self._wndproc, ctypes.c_void_p)
            wc.hInstance = hinst
            wc.hbrBackground = brush
            wc.lpszClassName = self._class_name
            if not u.RegisterClassExW(ctypes.byref(wc)):
                raise OSError("RegisterClassExW failed ({})".format(ctypes.get_last_error()))
            class_ok = True
            ex_style = (0x00000008  # WS_EX_TOPMOST
                        | 0x00000080  # WS_EX_TOOLWINDOW
                        | 0x00080000  # WS_EX_LAYERED (click-through)
                        | 0x00000020  # WS_EX_TRANSPARENT
                        | 0x08000000)  # WS_EX_NOACTIVATE
            hwnd = u.CreateWindowExW(ex_style, self._class_name, "Jason's Arcade Fullscreen",
                                     0x80000000, 0, 0, 1, 1, None, None, hinst, None)
            if not hwnd:
                raise OSError("CreateWindowExW failed ({})".format(ctypes.get_last_error()))
            self._hwnd = hwnd
            u.SetLayeredWindowAttributes(hwnd, 0, 255, 2)  # LWA_ALPHA
            self._loop()
        except Exception as exc:
            self._safe_log("true fullscreen window failed: {}".format(exc))
        finally:
            hwnd = self._hwnd
            if hwnd:
                try:
                    u.ShowWindow(hwnd, 0)
                except Exception:
                    pass
                try:
                    u.DestroyWindow(hwnd)
                except Exception:
                    pass
                self._hwnd = None
            if class_ok and hinst and self._class_name:
                try:
                    u.UnregisterClassW(self._class_name, hinst)
                except Exception:
                    pass
            if brush:
                try:
                    g.DeleteObject(brush)
                except Exception:
                    pass
            try:
                self._free_surface()
            except Exception:
                pass
            if self._timer:
                try:
                    k.CloseHandle(self._timer)
                except Exception:
                    pass
                self._timer = None

    def _loop(self):
        u, k = self._user32, self._k32
        msg = _MSG()
        prev_key = bool(u.GetAsyncKeyState(FULLSCREEN_VK) & 0x8000)
        was_active = False
        last_seq = -1
        last_dims = None
        bgra = None
        timer = self._timer
        rgba_view = None
        rect = [0, 0, 1, 1]
        last_topmost = 0.0
        force_draw = False
        shm_handle = None
        shm_view = None
        try:
            while not self._stop.is_set():
                while u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    u.TranslateMessage(ctypes.byref(msg))
                    u.DispatchMessageW(ctypes.byref(msg))
                now = time.monotonic()
                down = bool(u.GetAsyncKeyState(FULLSCREEN_VK) & 0x8000)
                if down and not prev_key:
                    self.toggle()
                prev_key = down
                active = self.is_active()
                if active != was_active:
                    if active:
                        rect = self._monitor_rect()
                        u.ShowWindow(self._hwnd, 4)  # SW_SHOWNOACTIVATE
                        u.SetWindowPos(self._hwnd, HWND_TOPMOST, rect[0], rect[1], rect[2], rect[3],
                                       0x0040 | 0x0010)  # SWP_SHOWWINDOW | SWP_NOACTIVATE
                        last_topmost = now
                        force_draw = True
                        self._safe_log("true fullscreen on ({}x{})".format(rect[2], rect[3]))
                    else:
                        u.ShowWindow(self._hwnd, 0)
                        self._safe_log("true fullscreen off")
                    was_active = active
                if active and self._hwnd:
                    if now - last_topmost >= 1.0:
                        u.SetWindowPos(self._hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                       0x0001 | 0x0002 | 0x0010)  # NOSIZE|NOMOVE|NOACTIVATE
                        last_topmost = now
                    if shm_view is None:
                        shm_handle = k.OpenFileMappingW(0x0004, False, SHM_NAME)
                        if shm_handle:
                            shm_view = k.MapViewOfFile(shm_handle, 0x0004, 0, 0, 0)
                            if not shm_view:
                                k.CloseHandle(shm_handle)
                                shm_handle = None
                    if shm_view:
                        def u32(off):
                            return ctypes.c_uint32.from_address(shm_view + off).value

                        if u32(20) == 0 and u32(0) == SHM_MAGIC and u32(16) == 0:
                            width, height = u32(4), u32(8)
                            seq = u32(12)
                            valid = (160 <= width <= MAX_OUT_W and 90 <= height <= MAX_OUT_H
                                     and seq != 0)
                            if valid and (force_draw or seq != last_seq
                                          or last_dims != (width, height)):
                                bytes_n = width * height * 4
                                if rgba_view is None or last_dims != (width, height):
                                    raw = (ctypes.c_ubyte * bytes_n).from_address(shm_view + SHM_HEADER)
                                    rgba_view = np.ctypeslib.as_array(raw).reshape(height, width, 4)
                                bgra = self._ensure_surface(width, height)
                                converted = False
                                if bgra is not None and u32(20) == 0 and u32(12) == seq:
                                    if cv2 is not None:
                                        try:
                                            cv2.cvtColor(rgba_view, cv2.COLOR_RGBA2BGRA, dst=bgra)
                                            converted = True
                                        except Exception:
                                            converted = False
                                    if not converted:
                                        bgra[..., 0] = rgba_view[..., 2]
                                        bgra[..., 1] = rgba_view[..., 1]
                                        bgra[..., 2] = rgba_view[..., 0]
                                        bgra[..., 3] = 255
                                    if (u32(12) == seq and u32(20) == 0 and u32(0) == SHM_MAGIC
                                            and u32(4) == width and u32(8) == height and u32(16) == 0):
                                        self._paint(width, height, rect)
                                        last_seq = seq
                                        last_dims = (width, height)
                                        force_draw = False
                self._wait(timer, 8 if active else 15)
        finally:
            if shm_view:
                try:
                    k.UnmapViewOfFile(shm_view)
                except Exception:
                    pass
            if shm_handle:
                try:
                    k.CloseHandle(shm_handle)
                except Exception:
                    pass

    def _paint(self, width, height, rect):
        u, g = self._user32, self._gdi32
        hwnd = self._hwnd
        mem_dc = self._mem_dc
        if not hwnd or not mem_dc:
            return
        mw, mh = rect[2], rect[3]
        hdc = u.GetDC(hwnd)
        if not hdc:
            return
        try:
            scale = min(mw / float(width), mh / float(height))
            dw, dh = max(1, int(round(width * scale))), max(1, int(round(height * scale)))
            dx, dy = (mw - dw) // 2, (mh - dh) // 2
            if dw != mw or dh != mh:
                g.PatBlt(hdc, 0, 0, mw, mh, 0x00000042)  # BLACKNESS
            if dw == width and dh == height:
                g.BitBlt(hdc, dx, dy, dw, dh, mem_dc, 0, 0, 0x00CC0020)  # SRCCOPY
            else:
                g.SetStretchBltMode(hdc, 3)  # COLORONCOLOR
                g.StretchBlt(hdc, dx, dy, dw, dh, mem_dc, 0, 0, width, height,
                             0x00CC0020)  # SRCCOPY
        finally:
            u.ReleaseDC(hwnd, hdc)


# ---------------------------------------------------------------- music


class Music:
    """Arcade music through the Windows MCI player (no extra modules needed)."""

    def __init__(self, path, log):
        self.log = log
        self.alias = "ps2arcademusic"
        self.ok = False
        self.wanted = False
        self._winmm = ctypes.WinDLL("winmm")
        if not os.path.exists(path):
            log("music file not found: {}".format(path))
            return
        err = self._cmd('open "{}" type mpegvideo alias {}'.format(path, self.alias))
        if err:
            log("music open failed: {}".format(err))
            return
        self._cmd("setaudio {} volume to {}".format(self.alias, MUSIC_VOLUME))
        self.ok = True
        log("music ready: {}".format(os.path.basename(path)))

    def _cmd(self, cmd):
        buf = ctypes.create_unicode_buffer(256)
        code = self._winmm.mciSendStringW(cmd, buf, 255, None)
        if code:
            err = ctypes.create_unicode_buffer(256)
            self._winmm.mciGetErrorStringW(code, err, 255)
            return err.value or str(code)
        return None

    def play(self):
        if not self.ok:
            return
        self.wanted = True
        self._cmd("play {} from 0".format(self.alias))

    def stop(self):
        if not self.ok:
            return
        self.wanted = False
        self._cmd("stop {}".format(self.alias))

    def tick(self):
        """Start the track again when it reaches the end. Returns True when it restarted."""
        if not self.ok or not self.wanted:
            return False
        buf = ctypes.create_unicode_buffer(64)
        if self._winmm.mciSendStringW("status {} mode".format(self.alias), buf, 63, None) == 0:
            if buf.value.strip() == "stopped":
                self._cmd("play {} from 0".format(self.alias))
                return True
        return False

    def close(self):
        if not self.ok:
            return
        self.wanted = False
        self._cmd("close {}".format(self.alias))
        self.ok = False


# ---------------------------------------------------------------- video background


class VideoBackground:
    """Loops a video file and gives dimmed 1920x1080 RGBA pictures for the arcade background."""

    def __init__(self, path, log):
        self.path = path
        self.log = log
        self.cap = None
        self.rate = 30.0
        self.ok = False
        self._cv2 = None
        if not os.path.exists(path):
            log("background video not found: {}".format(path))
            return
        try:
            import cv2
            self._cv2 = cv2
            self.cap = cv2.VideoCapture(path)
            if not self.cap.isOpened():
                log("could not open background video: {}".format(path))
                self.cap = None
                return
            fps = self.cap.get(cv2.CAP_PROP_FPS)
            self.rate = fps if 1.0 <= fps <= 60.0 else 30.0
            self.ok = True
            log("background video ready: {} ({:.2f} fps)".format(os.path.basename(path), self.rate))
        except Exception as exc:
            log("background video failed: {}".format(exc))
            self.ok = False

    def _convert(self, bgr):
        """OpenCV BGR frame -> dimmed 1920x1080 RGBA picture (fills the screen, centre crop)."""
        cv2 = self._cv2
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]
        if (w, h) != (W, H):
            scale = max(W / w, H / h)
            nw, nh = max(W, int(round(w * scale))), max(H, int(round(h * scale)))
            rgb = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_LINEAR)
            x, y = (nw - W) // 2, (nh - H) // 2
            rgb = rgb[y:y + H, x:x + W]
        rgb = _DIM_LUT[rgb]
        alpha = np.full((H, W, 1), 255, np.uint8)
        return Image.fromarray(np.concatenate([rgb, alpha], axis=2), "RGBA")

    def restart(self):
        """Start the video again from the first frame (keeps it in step with the audio loop)."""
        if self.ok:
            self.cap.set(self._cv2.CAP_PROP_POS_FRAMES, 0)

    def frame(self):
        """Next video frame; starts again at the beginning after the end."""
        if not self.ok:
            return None
        ok, bgr = self.cap.read()
        if not ok:
            self.cap.set(self._cv2.CAP_PROP_POS_FRAMES, 0)
            ok, bgr = self.cap.read()
            if not ok:
                return None
        return self._convert(bgr)

    def frame_at(self, seconds):
        if not self.ok:
            return None
        self.cap.set(self._cv2.CAP_PROP_POS_MSEC, seconds * 1000.0)
        ok, bgr = self.cap.read()
        return self._convert(bgr) if ok else None


class ImageBackground:
    """One still picture for the arcade background (dimmed, 1920x1080 RGBA)."""

    def __init__(self, path, log):
        self.log = log
        self.ok = False
        self.rate = None
        self._img = None
        if not os.path.exists(path):
            log("background image not found: {}".format(path))
            return
        try:
            src = Image.open(path).convert("RGB")
            scale = max(W / src.width, H / src.height)
            nw, nh = max(W, int(round(src.width * scale))), max(H, int(round(src.height * scale)))
            src = src.resize((nw, nh), Image.LANCZOS)
            x, y = (nw - W) // 2, (nh - H) // 2
            src = src.crop((x, y, x + W, y + H))
            arr = _DIM_LUT[np.asarray(src, np.uint8)]
            alpha = np.full((H, W, 1), 255, np.uint8)
            self._img = Image.fromarray(np.concatenate([arr, alpha], axis=2), "RGBA")
            self.ok = True
            log("background image ready: {}".format(os.path.basename(path)))
        except Exception as exc:
            log("background image failed: {}".format(exc))

    def restart(self):
        pass

    def frame(self):
        return self._img

    def frame_at(self, seconds):
        return self._img


def make_background(path, log):
    """Still image background for .png/.jpg/.webp, otherwise the looping video."""
    if os.path.splitext(path)[1].lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        return ImageBackground(path, log)
    return VideoBackground(path, log)


# ---------------------------------------------------------------- drawing

_BG = None
_FONTS = {}
_OVERLAYS = {}


def F(kind, size):
    key = (kind, size)
    if key not in _FONTS:
        _FONTS[key] = font(kind, size)
    return _FONTS[key]


def build_background():
    top, bot = (26, 14, 62), (5, 3, 12)
    grad = Image.new("RGB", (1, H))
    for y in range(H):
        t = (y / (H - 1)) ** 0.85
        grad.putpixel((0, y), tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))
    bg = grad.resize((W, H)).convert("RGBA")

    rnd = random.Random(7)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ribbons = [
        (700, 150, 0.0042, 1.1, NEON_PINK + (70,), 90),
        (560, 110, 0.0030, 2.4, (255, 90, 190, 60), 60),
        (860, 130, 0.0050, 4.0, (235, 30, 150, 55), 50),
        (420, 80, 0.0026, 0.3, (190, 25, 120, 50), 40),
    ]
    for base_y, amp, freq, phase, color, width in ribbons:
        pts = [(x, base_y + amp * math.sin(x * freq + phase) + 0.02 * x) for x in range(-10, W + 20, 12)]
        ld.line(pts, fill=color, width=width, joint="curve")
    layer = layer.filter(ImageFilter.GaussianBlur(22))
    bg = Image.alpha_composite(bg, layer)

    stars = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stars)
    for _ in range(170):
        x = rnd.randint(0, W - 1)
        y = rnd.randint(0, int(H * 0.75))
        r = rnd.choice([1, 1, 1, 2])
        a = rnd.randint(30, 120)
        sd.ellipse([x, y, x + r, y + r], fill=(255, 225, 240, a))
    bg = Image.alpha_composite(bg, stars)

    floor = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(floor).rectangle([0, ARCADE_Y, W, H], fill=(3, 2, 8, 110))
    return Image.alpha_composite(bg, floor)


def background():
    global _BG
    if _BG is None:
        _BG = build_background()
    return _BG


_COVERS = {}
_COVER_LOCK = threading.Lock()
_COVER_REQUESTED = set()
_COVER_VERSION = 0
_FETCH_LOCK = threading.Lock()
_LOG = lambda msg: None

# 3D box covers from the vgs-covers-other repo (Xbox, Xbox 360 and other platforms)
VGS_RAW = "https://raw.githubusercontent.com/HarshitMaan/vgs-covers-other/main/"
VGS_TREE_API = "https://api.github.com/repos/HarshitMaan/vgs-covers-other/git/trees/main?recursive=1"
VGS_CACHE_AGE = 7 * 24 * 3600


def norm_name(text):
    """Name form used for matching: lower case, letters and digits only, joined by single dashes."""
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")


def http_get_bytes(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "PS2VI-Arcade"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(60 * 1024 * 1024)


def cached_fetch(url, path):
    """Text of url, cached at path for VGS_CACHE_AGE seconds. Uses the old cache when offline."""
    fresh = os.path.exists(path) and time.time() - os.path.getmtime(path) < VGS_CACHE_AGE
    if not fresh:
        try:
            data = http_get_bytes(url)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".tmp", "wb") as f:
                f.write(data)
            os.replace(path + ".tmp", path)
        except Exception as exc:
            if not os.path.exists(path):
                raise
            _LOG("using old {}: {}".format(os.path.basename(path), exc))
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def fetch_vgs_cover(game, covers_dir, platform):
    """Download the 3D box cover from the vgs-covers-other repo. Returns the file path or None."""
    if not covers_dir or not platform:
        return None
    try:
        tree = json.loads(cached_fetch(VGS_TREE_API, os.path.join(covers_dir, ".vgs-tree.json")))
        paths = [t["path"] for t in tree.get("tree", [])]
        manifests = sorted(p for p in paths
                           if p.startswith("manifest/{0}.".format(platform)) and p.endswith(".json"))
        if not manifests:
            _LOG("vgs: no cover list for platform {}".format(platform))
            return None
        manifest = json.loads(cached_fetch(
            VGS_RAW + urllib.parse.quote(manifests[0]),
            os.path.join(covers_dir, ".vgs-manifest-{}.json".format(platform)),
        ))
    except Exception as exc:
        _LOG("vgs: could not read the cover list: {}".format(exc))
        return None
    slugs = {}
    for g in manifest.get("games") or []:
        slug = g.get("slug")
        if slug:
            for t in [g.get("title")] + list(g.get("alt_titles") or []):
                if t:
                    slugs.setdefault(norm_name(t), slug)
    slug = None
    for name in cover_names(game):
        slug = slugs.get(norm_name(name))
        if slug:
            break
    if not slug:
        _LOG("vgs: no game for {}".format(game.get("title") or game.get("stem")))
        return None
    prefix = "art/{}/".format(platform)
    found = []
    for p in paths:
        if not p.startswith(prefix):
            continue
        parts = p.split("/")
        if len(parts) >= 5 and parts[3].split("--")[0] == slug and parts[4].startswith("box3d."):
            found.append(p)
    if not found:
        _LOG("vgs: no 3D cover for {}".format(slug))
        return None
    found.sort(key=lambda p: 0 if "ntsc-u" in p else 1)
    url = VGS_RAW + urllib.parse.quote(found[0])
    name = game.get("stem") or game.get("title") or slug
    path = os.path.join(covers_dir, name + ".png")
    try:
        data = http_get_bytes(url)
    except Exception as exc:
        _LOG("vgs: download failed for {}: {}".format(url, exc))
        return None
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        _LOG("vgs: file is not a PNG: {}".format(url))
        return None
    try:
        os.makedirs(covers_dir, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except Exception as exc:
        _LOG("vgs: could not save cover {}: {}".format(path, exc))
        return None
    _LOG("downloaded 3D cover {} from {}".format(slug, url))
    return path


def cover_names(game):
    """File names a cover for one game can have: rom name, title with region, title, serial."""
    names = []

    def add(n):
        if n and n not in names:
            names.append(n)

    title = game.get("title") or ""
    region = game.get("region") or ""
    add(game.get("stem") or "")
    if title and region and "(" not in title:
        add("{} ({})".format(title, region))
    add(title)
    add(game.get("serial") or "")
    return names


GAMETDB_LANG = {
    "USA": "US", "CANADA": "US", "MEXICO": "US", "BRAZIL": "US",
    "JAPAN": "JA", "KOREA": "KO", "RUSSIA": "RU",
    "GERMANY": "DE", "FRANCE": "FR", "SPAIN": "ES", "ITALY": "IT",
    "NETHERLANDS": "NL", "PORTUGAL": "PT", "AUSTRALIA": "AU",
    "SWEDEN": "SE", "DENMARK": "DK", "NORWAY": "NO", "FINLAND": "FI",
    "CHINA": "ZH", "TAIWAN": "ZH", "HONG KONG": "ZH",
}


def cover_lang(game):
    """GameTDB language folder for a cover URL: US, EN, JA and so on."""
    serial = (game.get("serial") or "").upper()
    if len(serial) == 6:
        c = serial[3]
        if c == "E":
            return "US"
        if c == "J":
            return "JA"
        if c == "K":
            return "KO"
        if c == "R":
            return "RU"
        if c in "WZ":
            return "ZH"
        if c in "PDFHISXY":
            return "EN"
    region = (game.get("region") or "").upper()
    return GAMETDB_LANG.get(region, "EN")


def cover_urls(game, template):
    """(name, URL) pairs to try for one cover URL template ({serial}, {title}, {region}, {lang})."""
    if "{serial}" in template:
        names = [game["serial"]] if game.get("serial") else []
    else:
        serial = game.get("serial")
        names = [n for n in cover_names(game) if n != serial]
    region = game.get("region") or ""
    langs = [cover_lang(game)]
    if "{lang}" in template:
        langs += [x for x in ("US", "EN") if x not in langs]
    pairs = []
    seen = set()
    for name in names:
        for lang in langs:
            url = (template.replace("{serial}", name).replace("{title}", name)
                   .replace("{region}", region).replace("{lang}", lang))
            url = urllib.parse.quote(url, safe=":/()")
            if url not in seen:
                seen.add(url)
                pairs.append((name, url))
    return pairs


def fetch_cover(game, covers_dir, url_template):
    """Download the cover for one game into covers_dir. Returns the file path or None."""
    if not covers_dir or not url_template:
        return None
    pairs = cover_urls(game, url_template)
    if not pairs:
        return None
    try:
        os.makedirs(covers_dir, exist_ok=True)
    except Exception as exc:
        _LOG("could not make covers folder {}: {}".format(covers_dir, exc))
        return None
    last_error = None
    for name, url in pairs:
        path = os.path.join(covers_dir, name + ".png")
        if os.path.exists(path):
            return path
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "PS2VI-Arcade"})
            with urllib.request.urlopen(req, timeout=8) as r:
                data = r.read(8 * 1024 * 1024)
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                last_error = exc
            continue
        except Exception as exc:
            last_error = exc
            continue
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            last_error = "not a PNG: " + url
            continue
        tmp = path + ".tmp"
        try:
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, path)
        except Exception as exc:
            last_error = exc
            continue
        _LOG("downloaded cover {} from {}".format(name, url))
        return path
    _LOG("no cover found for {} ({})".format(game.get("title") or game.get("stem"), last_error or "404"))
    return None


def request_cover(game, covers_dir):
    """Download a missing cover in the background so the arcade loop stays responsive."""
    global _COVER_VERSION
    if not covers_dir or not (game.get("cover_vgs") or game.get("cover_url")):
        return None
    key = (game.get("path"), covers_dir, game.get("cover_vgs"), game.get("cover_url"))
    with _COVER_LOCK:
        if key in _COVER_REQUESTED:
            return None
        _COVER_REQUESTED.add(key)

    def work():
        global _COVER_VERSION
        path = None
        try:
            with _FETCH_LOCK:
                if game.get("cover_vgs"):
                    path = fetch_vgs_cover(game, covers_dir, game["cover_vgs"])
                if path is None and game.get("cover_url"):
                    path = fetch_cover(game, covers_dir, game["cover_url"])
        except Exception as exc:
            _LOG("cover download failed for {}: {}".format(game.get("title") or game.get("stem"), exc))
        finally:
            with _COVER_LOCK:
                _COVER_VERSION += 1
        return path

    if "--preview" in sys.argv or "--preview-games" in sys.argv:
        return work()
    threading.Thread(target=work, daemon=True, name="cover-fetch").start()
    return None


def cover_for(game, height, emu_name="PS2"):
    key = (game["path"], height)
    if key in _COVERS:
        return _COVERS[key]
    path = None
    covers_dir = game.get("covers") or ""
    candidates = cover_names(game)
    if covers_dir and os.path.isdir(covers_dir):
        for stem in candidates:
            for ext in (".png", ".jpg", ".jpeg"):
                c = os.path.join(covers_dir, stem + ext)
                if os.path.exists(c):
                    path = c
                    break
            if path:
                break
    if path is None:
        path = request_cover(game, covers_dir)
    img = None
    if path:
        try:
            src = Image.open(path).convert("RGBA")
            img = src.resize((max(1, int(src.width * height / src.height)), height), Image.LANCZOS)
        except Exception as exc:
            _LOG("could not open cover {}: {}".format(path, exc))
            img = None
    if img is None:
        w = int(height * 0.64)
        img = Image.new("RGBA", (w, height), (30, 34, 58, 255))
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, w - 1, int(height * 0.11)], fill=(16, 18, 32, 255))
        d.text((int(w * 0.07), int(height * 0.055)), emu_name, font=F("bold", max(14, int(height * 0.040))),
               fill=(232, 232, 244, 255), anchor="lm")
        words, lines, line = game["title"].split(), [], ""
        f2 = F("bold", max(16, int(height * 0.058)))
        for word in words:
            trial = (line + " " + word).strip()
            if d.textlength(trial, font=f2) > w * 0.84 and line:
                lines.append(line)
                line = word
            else:
                line = trial
        if line:
            lines.append(line)
        y = int(height * 0.32)
        for ln in lines[:5]:
            d.text((w // 2, y), ln, font=f2, fill=(240, 240, 252, 255), anchor="mm")
            y += int(height * 0.075)
    _COVERS[key] = img
    return img


_CARDS = {}


def icon_file(emu):
    icon = emu.get("icon") or ""
    if not icon:
        return None
    path = icon if os.path.isabs(icon) else os.path.join(HERE, icon)
    return path if os.path.exists(path) else None


def emulator_card(emu, height):
    key = (emu["name"], height, emu.get("icon") or "", emu.get("count", 0), emu.get("subtitle") or "")
    if key in _CARDS:
        return _CARDS[key]
    w = int(height * 1.5)
    img = Image.new("RGBA", (w, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    count = emu.get("count", 0)
    if emu.get("subtitle"):
        count_text = emu["subtitle"]
    else:
        count_text = "{} game{}".format(count, "" if count == 1 else "s")
    icon = icon_file(emu)
    art = None
    if icon:
        try:
            src = Image.open(icon).convert("RGBA")
            scale = min(w * 0.88 / src.width, height * 0.76 / src.height)
            iw, ih = max(1, int(src.width * scale)), max(1, int(src.height * scale))
            art = src.resize((iw, ih), Image.LANCZOS)
        except Exception as exc:
            _LOG("could not open emulator icon {}: {}".format(icon, exc))
            art = None
    if art is not None:
        img.alpha_composite(art, ((w - art.width) // 2, int(height * 0.045)))
        d.text((w // 2, int(height * 0.875)), emu["name"], font=F("bold", int(height * 0.095)),
               fill=(246, 242, 255, 255), anchor="mm")
        d.text((w // 2, int(height * 0.955)), count_text, font=F("regular", int(height * 0.05)),
               fill=(206, 200, 232, 255), anchor="mm")
    else:
        d.text((w // 2, int(height * 0.40)), emu["name"], font=F("bold", int(height * 0.17)),
               fill=(246, 242, 255, 255), anchor="mm")
        d.text((w // 2, int(height * 0.58)), count_text,
               font=F("regular", int(height * 0.065)), fill=(206, 200, 232, 255), anchor="mm")
    mask = Image.new("L", (w, height), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, height - 1], radius=int(height * 0.07), fill=255)
    img.putalpha(ImageChops.multiply(img.getchannel("A"), mask))
    _CARDS[key] = img
    return img


_REFLECTIONS = {}


def reflection_of(cover, height=104):
    key = (id(cover), height)
    if key in _REFLECTIONS:
        return _REFLECTIONS[key]
    refl = cover.transpose(Image.FLIP_TOP_BOTTOM)
    refl = refl.crop((0, 0, refl.width, min(height, refl.height)))
    ramp = Image.new("L", (1, refl.height))
    for y in range(refl.height):
        ramp.putpixel((0, y), int(120 * (1 - y / max(1, refl.height - 1)) ** 1.7))
    ramp = ramp.resize((refl.width, refl.height))
    refl = Image.new("RGBA", refl.size, NEON_PINK + (0,))
    refl.putalpha(ImageChops.multiply(cover.crop((0, cover.height - min(height, cover.height),
                                                  cover.width, cover.height)).getchannel("A"), ramp))
    refl = refl.filter(ImageFilter.GaussianBlur(1.4))
    _REFLECTIONS[key] = refl
    return refl


def pill(draw, x, y, label, size=25, tri=None):
    """One controller button chip. Returns the x after it."""
    f = F("bold", max(16, size - 4))
    tw = draw.textlength(label, font=f) if label else 0
    h = size + 12
    w = max(h, int(tw) + 26)
    r = h // 2
    draw.rounded_rectangle([x, y - h // 2, x + w, y + h // 2], radius=r, fill=(238, 238, 246, 255))
    cx = x + w // 2
    if tri == "left":
        draw.polygon([(cx - 7, y), (cx + 6, y - 8), (cx + 6, y + 8)], fill=(20, 20, 30, 255))
    elif tri == "right":
        draw.polygon([(cx + 7, y), (cx - 6, y - 8), (cx - 6, y + 8)], fill=(20, 20, 30, 255))
    elif tri == "down":
        draw.polygon([(cx, y + 7), (cx - 8, y - 6), (cx + 8, y - 6)], fill=(20, 20, 30, 255))
    else:
        draw.text((cx, y - 1), label, font=f, fill=(20, 20, 30, 255), anchor="mm")
    return x + w


def hint_bar(draw, y, segments):
    """Bottom hints line, centred."""
    f = F("regular", 26)
    width = 0
    for kind, val, tri in segments:
        if kind == "pill":
            pf = F("bold", 21)
            tw = draw.textlength(val, font=pf) if val else 0
            width += max(37, int(tw) + 26) + 8
        elif kind == "text":
            width += draw.textlength(val, font=f) + 8
        elif kind == "gap":
            width += 22
        elif kind == "gap2":
            width += 40
    x = (W - width) // 2
    for kind, val, tri in segments:
        if kind == "pill":
            x = pill(draw, x, y, val, size=25, tri=tri) + 8
        elif kind == "text":
            draw.text((x, y - 1), val, font=f, fill=(222, 222, 236, 255), anchor="lm")
            x += draw.textlength(val, font=f) + 8
        elif kind == "gap":
            x += 22
        elif kind == "gap2":
            x += 40


def selected_glow(img, item, x, y, bottom_cut=0.0):
    """Add a soft neon pink glow behind one selected item using its own outline."""
    pad = 64
    size = (item.width + pad * 2, item.height + pad * 2)
    mask = Image.new("L", size, 0)
    mask.paste(item.getchannel("A"), (pad, pad))
    if bottom_cut > 0:
        cut_y = pad + int(item.height * (1.0 - bottom_cut))
        cut_mask = Image.new("L", size, 0)
        cut_mask.paste(mask.crop((0, 0, size[0], cut_y)), (0, 0))
        if cut_mask.getbbox() is not None:
            mask = cut_mask
    mask = mask.filter(ImageFilter.GaussianBlur(32))
    glow_alpha = mask.point(lambda v: min(220, int(v * 1.25)))
    glow = Image.new("RGBA", size, NEON_PINK + (0,))
    glow.putalpha(glow_alpha)
    img.alpha_composite(glow, (x - pad, y - pad))


def draw_stage(img, sel_img, others, glow_bottom_cut=0.0):
    """Arcade line, glow, reflections and covers. Returns the selected cover corner."""
    other_w = others[0][1].width if others else int(OTHER_H * 0.64)
    offset = sel_img.width // 2 + GAP + other_w // 2
    gx = CENTER_X - sel_img.width // 2
    gy = ARCADE_Y - sel_img.height

    selected_glow(img, sel_img, gx, gy, glow_bottom_cut)

    for delta, cov in others:
        x = CENTER_X + delta * offset - cov.width // 2
        img.alpha_composite(reflection_of(cov), (x, ARCADE_Y + 6))
    img.alpha_composite(reflection_of(sel_img), (gx, ARCADE_Y + 6))

    for delta, cov in others:
        dark = ImageEnhance.Brightness(cov).enhance(0.52)
        x = CENTER_X + delta * offset - cov.width // 2
        y = ARCADE_Y - cov.height
        img.alpha_composite(dark, (x, y))

    img.alpha_composite(sel_img, (gx, gy))
    return gx, gy


def arcade_line(img):
    line = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(line).rectangle([70, ARCADE_Y, W - 70, ARCADE_Y + 2], fill=NEON_PINK + (105,))
    return Image.alpha_composite(img, line.filter(ImageFilter.GaussianBlur(0.8)))


def header(draw, title, subtitle, page):
    hx = 96
    d = draw
    d.text((hx, 86), title, font=F("bold", 46), fill=(246, 242, 255, 255), anchor="lm")
    hx += int(d.textlength(title, font=F("bold", 46))) + 18
    d.text((hx, 88), subtitle, font=F("light", 40), fill=(196, 190, 222, 255), anchor="lm")
    d.text((W - 96, 88), page, font=F("regular", 32), fill=(222, 220, 238, 255), anchor="rm")


def overlay_base():
    """Transparent arcade layer with the dark floor band below the arcade line."""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(layer).rectangle([0, ARCADE_Y, W, H], fill=(3, 2, 8, 110))
    return layer


def overlay_for(key, build):
    """Cached transparent UI layer (cards, covers, text, hints) for one arcade state."""
    img = _OVERLAYS.get(key)
    if img is None:
        if len(_OVERLAYS) >= 12:
            _OVERLAYS.clear()
        img = arcade_line(build())
        _OVERLAYS[key] = img
    return img


def draw_emulators(img, emus, sel):
    n = len(emus)
    if n == 0:
        d = ImageDraw.Draw(img)
        d.text((CENTER_X, H // 2 - 30), "No emulators", font=F("bold", 56), fill=(238, 238, 248, 255), anchor="mm")
        d.text((CENTER_X, H // 2 + 44), "Add them to " + CONFIG_FILE, font=F("regular", 30),
               fill=(170, 170, 190, 255), anchor="mm")
    else:
        sel_img = emulator_card(emus[sel], 520)
        others = [(delta, emulator_card(emus[sel + delta], 380))
                  for delta in (-1, 1) if 0 <= sel + delta < n]
        draw_stage(img, sel_img, others, glow_bottom_cut=0.16)
        emu = emus[sel]
        d = ImageDraw.Draw(img)
        d.text((CENTER_X, 884), emu["name"], font=F("bold", 52), fill=(246, 244, 255, 255), anchor="mm")
        count = emu.get("count", 0)
        if emu.get("subtitle"):
            d.text((CENTER_X, 938), emu["subtitle"], font=F("regular", 28),
                   fill=(168, 168, 192, 255), anchor="mm")
        else:
            d.text((CENTER_X, 938), "{} game{} in {}".format(count, "" if count == 1 else "s", emu.get("roms", "")),
                   font=F("regular", 28), fill=(168, 168, 192, 255), anchor="mm")
        d.text((CENTER_X, 986), emu.get("action_hint") or "A Opens The Game List", font=F("regular", 28),
               fill=NEON_PINK + (255,), anchor="mm")

    d = ImageDraw.Draw(img)
    header(d, "Arcade", "Choose an emulator", "{} / {}".format(sel + 1, max(1, n)))
    hint_bar(d, 1042, [
        ("pill", "A", None), ("text", "Open", None),
        ("gap", None, None),
        ("pill", "", "left"), ("pill", "", "right"), ("text", "Choose", None),
        ("gap", None, None),
        ("pill", "B", None), ("text", "Back", None),
    ])
    return img


def render_emulators(emus, sel, bg=None):
    if bg is None:
        return draw_emulators(arcade_line(background().copy()), emus, sel)
    key = ("emulators", sel, len(emus), tuple(e.get("count", 0) for e in emus))
    return Image.alpha_composite(bg, overlay_for(key, lambda: draw_emulators(overlay_base(), emus, sel)))


def draw_arcade(img, emu, games, sel, resume_available):
    n = len(games)

    if n == 0:
        d = ImageDraw.Draw(img)
        d.text((CENTER_X, H // 2 - 30), "No games found", font=F("bold", 56), fill=(238, 238, 248, 255), anchor="mm")
        d.text((CENTER_X, H // 2 + 44), "Put disc images in " + (emu.get("roms") or ""), font=F("regular", 30),
               fill=(170, 170, 190, 255), anchor="mm")
    else:
        sel_img = cover_for(games[sel], SEL_H, emu["name"])
        others = []
        for delta in (-1, 1):
            idx = sel + delta
            if 0 <= idx < n:
                others.append((delta, cover_for(games[idx], OTHER_H, emu["name"])))
        draw_stage(img, sel_img, others)

        game = games[sel]
        d = ImageDraw.Draw(img)
        d.text((CENTER_X, 884), game["title"], font=F("bold", 52), fill=(246, 244, 255, 255), anchor="mm")
        sub = "  \u00b7  ".join(x for x in (game.get("serial") or "", game.get("region") or "") if x)
        if sub:
            d.text((CENTER_X, 938), sub, font=F("regular", 30), fill=(168, 168, 192, 255), anchor="mm")
        if resume_available:
            d.text((CENTER_X, 986), "Saved Point Found \u00b7 A Loads Last Autosave \u00b7 X Starts Fresh",
                   font=F("regular", 28), fill=NEON_PINK + (255,), anchor="mm")
        else:
            d.text((CENTER_X, 986), "A Plays From The Start \u00b7 No Autosave Yet", font=F("regular", 28),
                   fill=(168, 168, 192, 255), anchor="mm")

    d = ImageDraw.Draw(img)
    header(d, emu["name"], "Arcade", "{} / {}".format(sel + 1, max(1, n)))
    hint_bar(d, 1042, [
        ("pill", "A", None), ("text", "Load / Play", None),
        ("gap", None, None),
        ("pill", "X", None), ("text", "Start Fresh", None),
        ("gap", None, None),
        ("pill", "", "left"), ("pill", "", "right"), ("text", "Choose", None),
        ("gap", None, None),
        ("pill", "LB", None), ("pill", "RB", None), ("text", "First / Last", None),
        ("gap", None, None),
        ("pill", "B", None), ("text", "Emulators", None),
        ("gap2", None, None),
        ("text", "In A Game: Hold", None), ("pill", "LT", None), ("pill", "", "down"), ("text", "Back To The Arcade", None),
    ])
    return img


def render_arcade(emu, games, sel, resume_available, bg=None):
    if bg is None:
        return draw_arcade(arcade_line(background().copy()), emu, games, sel, resume_available)
    key = ("games", emu["name"], emu.get("roms"), game_sel_key(games), sel, resume_available)
    return Image.alpha_composite(bg, overlay_for(key, lambda: draw_arcade(overlay_base(), emu, games, sel, resume_available)))


def game_sel_key(games):
    return tuple(g["path"] for g in games)


# ---------------------------------------------------------------- mouse on the arcade menu

_ARCADE_CURSOR = None


def arcade_cursor_sprite():
    """The mouse pointer arrow for the arcade menu (1920x1080 UI pixels)."""
    global _ARCADE_CURSOR
    if _ARCADE_CURSOR is None:
        if mouse_cursor_sprite is not None:
            _ARCADE_CURSOR = mouse_cursor_sprite()
        else:
            img = Image.new("RGBA", (32, 44), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            pts = [(2, 2), (2, 35), (11, 27), (17, 41), (23, 38), (17, 25), (28, 24)]
            d.polygon(pts, fill=(255, 255, 255, 255))
            d.line(pts + [pts[0]], fill=(20, 16, 40, 255), width=3)
            _ARCADE_CURSOR = img
    return _ARCADE_CURSOR


def stage_hit_boxes(sel_img, others):
    """(delta, box) for the centre card and side cards, matching draw_stage."""
    other_w = others[0][1].width if others else int(OTHER_H * 0.64)
    offset = sel_img.width // 2 + GAP + other_w // 2
    boxes = []
    for delta, cov in others:
        x = CENTER_X + delta * offset - cov.width // 2
        y = ARCADE_Y - cov.height
        boxes.append((delta, (x, y, x + cov.width, y + cov.height)))
    gx = CENTER_X - sel_img.width // 2
    gy = ARCADE_Y - sel_img.height
    boxes.append((0, (gx, gy, gx + sel_img.width, gy + sel_img.height)))
    return boxes


def arcade_item_boxes(mode, emulators, emu_sel, game_sel):
    """Visible item boxes: [(item index, (x0, y0, x1, y1)), ...]."""
    if mode == "emulators":
        items = emulators
        sel = emu_sel
        if not items:
            return []
        sel_img = emulator_card(items[sel], 520)
        others = [(delta, emulator_card(items[sel + delta], 380))
                  for delta in (-1, 1) if 0 <= sel + delta < len(items)]
    elif mode == "games":
        if not emulators or not emulators[emu_sel].get("games"):
            return []
        items = emulators[emu_sel]["games"]
        sel = game_sel
        name = emulators[emu_sel].get("name") or "PS2"
        sel_img = cover_for(items[sel], SEL_H, name)
        others = []
        for delta in (-1, 1):
            idx = sel + delta
            if 0 <= idx < len(items):
                others.append((delta, cover_for(items[idx], OTHER_H, name)))
    else:
        return []
    result = []
    for delta, box in stage_hit_boxes(sel_img, others):
        x0, y0, x1, y1 = box
        x0, y0 = max(0, int(x0)), max(0, int(y0))
        x1, y1 = min(W, int(x1)), min(H, int(y1))
        if x1 > x0 and y1 > y0:
            result.append((sel + delta, (x0, y0, x1, y1)))
    return result


def arcade_hit(mx, my, mode, emulators, emu_sel, game_sel):
    """The item under the pointer: (index, box) or None. The centre card is checked first."""
    boxes = arcade_item_boxes(mode, emulators, emu_sel, game_sel)
    if not boxes:
        return None
    sel = emu_sel if mode == "emulators" else game_sel
    boxes.sort(key=lambda b: 0 if b[0] == sel else 1)
    for idx, (x0, y0, x1, y1) in boxes:
        if x0 <= mx <= x1 and y0 <= my <= y1:
            return idx, (x0, y0, x1, y1)
    return None


# ---------------------------------------------------------------- window capture


def fit_screen(img):
    """Fit a picture into the game's output size with black bars."""
    if img.size == (OUT_W, OUT_H):
        return img
    scale = min(OUT_W / img.width, OUT_H / img.height)
    size = (max(1, int(img.width * scale)), max(1, int(img.height * scale)))
    out = Image.new("RGB", (OUT_W, OUT_H), (0, 0, 0))
    out.paste(img.resize(size, Image.LANCZOS), ((OUT_W - size[0]) // 2, (OUT_H - size[1]) // 2))
    return out


class WindowCapture:
    """Copies one emulator window to the TV, with the window kept behind the game."""

    def __init__(self, pid, out, log, size=None, auto_crop=False, foreground=False,
                 hidden_start=False, hidden_match=None, hidden_exclude=None, keepalive=None):
        self.pid = pid
        self.out = out
        self.log = log
        self.auto_crop = auto_crop
        self.foreground = foreground
        self.hidden_start = hidden_start
        self.hidden_match = tuple(str(m).lower() for m in (hidden_match or ()))
        self.hidden_exclude = tuple(str(m).lower() for m in (hidden_exclude or ()))
        self.keepalive = keepalive
        self.output_ready = threading.Event()
        self._parked = False
        self._park_stop = threading.Event()
        self._park_thread = None
        self._crop_box = None
        self._crop_mask = None
        self._crop_frames = 0
        self._crop_valid = 0
        self._crop_t0 = None
        self.cap_w, self.cap_h = size or (CAP_W, CAP_H)
        self._fps_since = time.monotonic()
        self._fps_frames = 0
        self.hwnd = None
        self.control = None
        self.capture = None
        self.crop = None
        self.frames = 0
        self._frame_size = None
        self._last_file = 0.0
        self._find_window()

    def _send_keepalive(self):
        if self.keepalive is None:
            return
        try:
            self.keepalive()
        except Exception:
            pass

    def _find_window(self, timeout=25.0):
        t0 = time.time()
        last_keep = 0.0
        while time.time() - t0 < timeout:
            if self.hidden_start:
                wins = []
                for w in windows_of(self.pid, visible_only=False):
                    if w[1] < 200 or w[2] < 200:
                        continue
                    cls, title = window_names(w[0])
                    cl, tl = cls.lower(), title.lower()
                    if not tl.strip() or tl.startswith("_q_") or cl.startswith("_q_"):
                        continue
                    if self.hidden_match and not any(m in cl or m in tl for m in self.hidden_match):
                        continue
                    if self.hidden_exclude and any(m in cl or m in tl for m in self.hidden_exclude):
                        continue
                    wins.append((w[0], w[1], w[2], True))
            else:
                wins = windows_of(self.pid)
            if wins:
                if self.hidden_start:
                    wins.sort(key=lambda w: (w[3], w[1] * w[2]), reverse=True)
                else:
                    wins.sort(key=lambda w: w[1] * w[2], reverse=True)
                self.hwnd = wins[0][0]
                if self.hidden_start:
                    self._park_offscreen()
                    self._park_thread = threading.Thread(target=self._park_guard, daemon=True)
                    self._park_thread.start()
                self._prepare_window()
                self.log("capture window found after {:.1f}s".format(time.time() - t0))
                return True
            now = time.time()
            if now - last_keep >= 0.25:
                last_keep = now
                self._send_keepalive()
            time.sleep(0.01 if self.hidden_start else 0.3)
        if self.hidden_start:
            show_process_windows(self.pid)
        self.log("no window for pid {}".format(self.pid))
        return False

    def _park_offscreen(self):
        """Keep the emulator hidden off-screen while it starts and capture connects."""
        self._parked = True
        _user32.SetWindowPos(self.hwnd, HWND_BOTTOM, OFFSCREEN_X, OFFSCREEN_Y,
                             0, 0, SWP_NOSIZE | SWP_NOACTIVATE)
        _user32.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE, still off-screen

    def _park_guard(self):
        while not self._park_stop.is_set():
            if self._parked and self.hwnd:
                try:
                    _user32.SetWindowPos(self.hwnd, HWND_BOTTOM, OFFSCREEN_X, OFFSCREEN_Y,
                                         0, 0, SWP_NOSIZE | SWP_NOACTIVATE)
                except Exception:
                    pass
            time.sleep(0.02)

    def _release_offscreen(self):
        self._parked = False
        self._park_stop.set()
        if self._park_thread is not None:
            self._park_thread.join(timeout=1.0)
            self._park_thread = None
        after = HWND_TOPMOST if self.foreground else HWND_BOTTOM
        _user32.SetWindowPos(self.hwnd, after, 0, 0, 0, 0,
                             SWP_NOSIZE | SWP_NOACTIVATE)
        if self.foreground:
            force_foreground(self.hwnd)
            self.log("keyboard/mouse mode: emulator window is in front")

    def _prepare_window(self):
        """Size the window to the game's output. Controller mode keeps it behind the game;
        keyboard mode brings it to the front so it gets the keyboard and mouse."""
        self._resize_window()
        for _ in range(4):
            time.sleep(0.1)
            self._send_keepalive()
        self._update_crop()
        if self.foreground and not self._parked:
            for _ in range(3):
                time.sleep(0.1)
                self._send_keepalive()
            force_foreground(self.hwnd)
            self.log("keyboard/mouse mode: emulator window is in front")

    def _resize_window(self):
        rect = wintypes.RECT()
        crect = wintypes.RECT()
        _user32.GetWindowRect(self.hwnd, ctypes.byref(rect))
        _user32.GetClientRect(self.hwnd, ctypes.byref(crect))
        bw = (rect.right - rect.left) - crect.right
        bh = (rect.bottom - rect.top) - crect.bottom
        after = HWND_TOPMOST if self.foreground else HWND_BOTTOM
        x, y = (OFFSCREEN_X, OFFSCREEN_Y) if self._parked else (0, 0)
        _user32.SetWindowPos(self.hwnd, after, x, y, self.cap_w + bw, self.cap_h + bh,
                             SWP_NOACTIVATE | (0 if self.foreground else 0))

    def _keep_size(self):
        """The emulator sets its own window size while it starts; set ours again for a while."""
        t0 = time.time()
        while time.time() - t0 < 20 and self.control is not None:
            try:
                crect = wintypes.RECT()
                _user32.GetClientRect(self.hwnd, ctypes.byref(crect))
                if (crect.right, crect.bottom) != (self.cap_w, self.cap_h):
                    self._resize_window()
                else:
                    after = HWND_TOPMOST if self.foreground else HWND_BOTTOM
                    _user32.SetWindowPos(self.hwnd, after, 0, 0, 0, 0,
                                         SWP_NOACTIVATE | 0x0001 | 0x0002)
            except Exception:
                pass
            time.sleep(1.0)

    def _update_crop(self):
        """Where the client area sits inside the capture frame.

        The capture frame covers the window's visible frame (DWM extended frame bounds), which is
        smaller than GetWindowRect because that one includes the invisible resize borders.
        """
        left = top = None
        try:
            ext = wintypes.RECT()
            if ctypes.WinDLL("dwmapi").DwmGetWindowAttribute(
                wintypes.HWND(self.hwnd), 9, ctypes.byref(ext), ctypes.sizeof(ext)
            ) == 0 and ext.right > ext.left and ext.bottom > ext.top:
                left, top = ext.left, ext.top
        except Exception:
            pass
        if left is None:
            rect = wintypes.RECT()
            _user32.GetWindowRect(self.hwnd, ctypes.byref(rect))
            left, top = rect.left, rect.top
        crect = wintypes.RECT()
        _user32.GetClientRect(self.hwnd, ctypes.byref(crect))
        pt = wintypes.POINT(0, 0)
        _user32.ClientToScreen(self.hwnd, ctypes.byref(pt))
        self.crop = (max(0, pt.x - left), max(0, pt.y - top), crect.right, crect.bottom)

    def _sample_crop(self, sub):
        """Find the game picture inside the captured client area (black borders around it)."""
        h, w = sub.shape[:2]
        gray = sub[:, :, :3].max(axis=2)
        mask = gray > 8
        if self._crop_mask is None or self._crop_mask.shape != mask.shape:
            # the emulator window changes size while it starts: start the sample again
            self._crop_mask = mask.copy()
            self._crop_frames = 1
            self._crop_valid = 1 if mask.any() else 0
            return
        self._crop_frames += 1
        self._crop_mask |= mask
        if mask.any():
            self._crop_valid += 1
        if self._crop_valid < 15 and self._crop_frames < 180:
            return
        # A picture row/column must have brightness across at least 3% of its length,
        # so a few stray window border pixels cannot keep a black border in the crop.
        m = self._crop_mask
        rows = np.where(m.sum(axis=1) > w * 0.03)[0]
        cols = np.where(m.sum(axis=0) > h * 0.03)[0]
        if len(rows) and len(cols):
            x0, y0, x1, y1 = int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1
        else:
            x0, y0, x1, y1 = 0, 0, w, h
        # keep at least 80% of each side so dark game scenes cannot crop the picture
        max_dx, max_dy = int(w * 0.10), int(h * 0.10)
        x0 = min(max(x0, 0), max_dx)
        y0 = min(max(y0, 0), max_dy)
        x1 = max(min(x1, w), w - max_dx)
        y1 = max(min(y1, h), h - max_dy)
        if x1 - x0 < w * 0.8 or y1 - y0 < h * 0.8:
            x0, y0, x1, y1 = 0, 0, w, h
        self._crop_box = (x0, y0, x1 - x0, y1 - y0)
        self.log("auto crop: picture {}x{} at ({},{}) inside {}x{}".format(
            x1 - x0, y1 - y0, x0, y0, w, h))

    def start(self):
        from windows_capture import WindowsCapture

        deadline = time.time() + 20.0
        last_error = None
        attempts = 0
        missing = 0
        while time.time() < deadline:
            attempts += 1
            try:
                cap = WindowsCapture(cursor_capture=False, draw_border=False, window_hwnd=int(self.hwnd))

                @cap.event
                def on_frame_arrived(frame, capture_control):
                    self._on_frame(frame)

                @cap.event
                def on_closed():
                    self.log("capture closed")

                self.capture = cap
                self.control = cap.start_free_threaded()
                self.log("capture started")
                if self.hidden_start:
                    self._release_offscreen()
                threading.Thread(target=self._keep_size, daemon=True).start()
                return True
            except Exception as exc:
                last_error = exc
                self.capture = None
                self.control = None
                self.log("capture start failed (attempt {}): {}".format(attempts, exc))
                time.sleep(0.5)
                # Project64 and other emulators recreate or finish creating their window while starting.
                wins = windows_of(self.pid)
                if not wins:
                    missing += 1
                    if missing >= 10:
                        break
                    continue
                missing = 0
                wins.sort(key=lambda w: w[1] * w[2], reverse=True)
                new_hwnd = wins[0][0]
                if new_hwnd != self.hwnd:
                    self.hwnd = new_hwnd
                    self.log("capture window changed to {}".format(new_hwnd))
                if self.hidden_start:
                    self._park_offscreen()
                try:
                    self._prepare_window()
                except Exception as prep_exc:
                    self.log("could not prepare capture window: {}".format(prep_exc))
        if self.hidden_start and self.hwnd:
            self._release_offscreen()
        self.log("could not start capture: {}".format(last_error))
        return False

    def _on_frame(self, frame):
        try:
            buf = frame.frame_buffer
            h, w = buf.shape[:2]
            if self._frame_size != (w, h):
                self._frame_size = (w, h)
                self._update_crop()
            ox, oy, cw, ch = self.crop
            ox = min(ox, w - 1)
            oy = min(oy, h - 1)
            cw = min(cw, w - ox)
            ch = min(ch, h - oy)
            sub = buf[oy:oy + ch, ox:ox + cw]
            if self.auto_crop:
                if self._crop_box is None:
                    if self._crop_t0 is None:
                        self._crop_t0 = time.monotonic()
                    # wait for the emulator to finish starting before looking for the picture
                    if (time.monotonic() - self._crop_t0 >= 4.0
                            and sub.shape[:2] == (self.cap_h, self.cap_w)):
                        self._sample_crop(sub)
                if self._crop_box is not None:
                    cx, cy, cw2, ch2 = self._crop_box
                    if cw2 <= sub.shape[1] and ch2 <= sub.shape[0]:
                        sub = sub[cy:cy + ch2, cx:cx + cw2]
            self.frames += 1
            now = time.monotonic()
            write_file = now - self._last_file >= 0.9
            if write_file:
                self._last_file = now
            if buf.dtype == np.uint8 and buf.ndim == 3 and buf.shape[2] == 4:
                # BGRA picture from the capture buffer: scale and copy straight into the TV buffer.
                self.out.send_bgra(sub, write_file=write_file)
            else:
                img = Image.fromarray(np.ascontiguousarray(sub[:, :, [2, 1, 0]]))
                img = fit_screen(img).convert("RGBA")
                self.out.send(img, write_file=write_file, game=True)
            self.output_ready.set()
            self._fps_frames += 1
            if now - self._fps_since >= 5.0:
                self.log("capture: {:.1f} frames/s".format(self._fps_frames / (now - self._fps_since)))
                self._fps_since = now
                self._fps_frames = 0
        except Exception as exc:
            self.log("capture frame error: {}".format(exc))

    def stop(self):
        try:
            if self.control is not None:
                self.control.stop()
        except Exception:
            pass
        try:
            if self.control is not None:
                self.control.wait()
        except Exception:
            pass
        self.control = None
        self.capture = None


# ---------------------------------------------------------------- emulator control


def launch(emu, game, use_resume, log):
    exe = emu["exe"]
    cwd = os.path.expandvars(os.path.expanduser(emu.get("cwd") or os.path.dirname(exe)))
    kind = autosave_kind(emu)
    env = os.environ.copy()
    env["PS2VI_TV_OUT"] = LIVE_FILE
    state = resume_state(game, emu) if use_resume else None
    if kind == "xemu":
        snap, loaded = _xemu_prepare_env(emu, game, use_resume, env)
        state = loaded
        log("Xemu autosave: save={} load={}".format(snap, loaded or "no"))
    if emu.get("kind") == "tv":
        if emu.get("args"):
            # Other direct TV builds, such as Dolphin TV: start with their own args, hidden.
            args = [exe]
            for part in emu["args"]:
                args.append(part.replace("{game}", game["path"]))
            if kind == "dolphin" and state:
                args[1:1] = ["-s", state]
        else:
            args = [exe, "-nogui", "-fastboot"]
            if state:
                args += ["-statefile", state]
            args.append(game["path"])
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0
        flags = 0x00000080  # HIGH_PRIORITY_CLASS
        if emu.get("args"):
            proc = subprocess.Popen(args, cwd=cwd, env=env, startupinfo=si, creationflags=flags,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            flags |= CREATE_NO_WINDOW
            proc = subprocess.Popen(args, cwd=cwd, env=env, creationflags=flags,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if kind == "project64" and state:
            threading.Thread(target=_resume_project64_worker, args=(proc, log), daemon=True).start()
        log("launch direct pid={} resume={} game={}".format(proc.pid, state or "no", game["path"]))
        return proc

    if emu.get("pcsx2"):
        args = [exe, "-portable"]
        if emu.get("nogui", True):
            args.append("-nogui")
        args.append("-fastboot")
        if state:
            args += ["-statefile", state]
        args.append(game["path"])
    else:
        args = [exe]
        for part in emu.get("args") or ["{game}"]:
            args.append(part.replace("{game}", game["path"]))
        if kind == "dolphin" and state:
            args[1:1] = ["-s", state]
    exe_name = os.path.basename(exe).lower()
    hide_start = exe_name in ("project64.exe", "xemu.exe", "pcsx2-qt.exe")
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0 if hide_start else 4  # hidden for Project64/Xemu/PCSX2; SW_SHOWNOACTIVATE others
    flags = 0x00000080  # HIGH_PRIORITY_CLASS: steadier sound while the game runs
    proc = subprocess.Popen(args, cwd=cwd, env=env, startupinfo=si, creationflags=flags,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if kind == "project64" and state:
        threading.Thread(target=_resume_project64_worker, args=(proc, log), daemon=True).start()
    log("launch pid={} resume={} game={}".format(proc.pid, state or "no", game["path"]))
    return proc


def close_emulator(proc, log, emu=None, game=None):
    if emu is not None and game is not None:
        _autosave_before_close(proc, emu, game, log)
    pid = proc.pid
    sent = close_process_windows(pid)
    log("close emulator pid={} windows={}".format(pid, sent))
    try:
        proc.wait(timeout=EXIT_TIMEOUT_S)
        log("emulator closed cleanly")
    except subprocess.TimeoutExpired:
        log("emulator did not close in time; killing")
        try:
            proc.kill()
            proc.wait(timeout=3)
        except Exception:
            pass
    if emu is not None and game is not None and autosave_kind(emu) == "xemu":
        _xemu_finish_autosave(emu, game, log)


def strip_live(log):
    try:
        os.remove(LIVE_FILE)
        log("removed live frame file")
    except FileNotFoundError:
        pass
    except Exception as exc:
        log("could not remove live frame file: {}".format(exc))


# ---------------------------------------------------------------- main


def main():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass

    log_path = os.path.join(HERE, "arcade.log")
    log_file = open(log_path, "a", encoding="utf-8")
    log_lock = threading.Lock()

    def log(msg):
        with log_lock:
            log_file.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
            log_file.flush()

    global _LOG
    _LOG = log

    if "--preview" in sys.argv or "--preview-games" in sys.argv:
        emus = load_emulators(log)
        for e in emus:
            e["games"] = find_games(e)
            e["count"] = len(e["games"])
        bg_img = None
        if "--bg-time" in sys.argv:
            t = float(sys.argv[sys.argv.index("--bg-time") + 1])
            bg_img = make_background(BG_FILE, log).frame_at(t)
        sel = int(sys.argv[sys.argv.index("--sel") + 1]) if "--sel" in sys.argv else 0
        if "--preview-games" in sys.argv:
            out_path = sys.argv[sys.argv.index("--preview-games") + 1]
            emu_idx = int(sys.argv[sys.argv.index("--emu") + 1]) if "--emu" in sys.argv else 0
            emu = emus[min(emu_idx, len(emus) - 1)]
            games = emu["games"]
            sel = min(max(sel, 0), max(0, len(games) - 1))
            img = render_arcade(emu, games, sel, resume_state(games[sel], emu) is not None if games else False, bg_img)
            img.convert("RGB").save(out_path)
            print("wrote", out_path, "emulator:", emu["name"],
                  "games:", [(g["title"], g["serial"], g["region"]) for g in games])
        else:
            out_path = sys.argv[sys.argv.index("--preview") + 1]
            sel = min(max(sel, 0), max(0, len(emus) - 1))
            img = render_emulators(emus, sel, bg_img)
            img.convert("RGB").save(out_path)
            print("wrote", out_path, "emulators:", [(e["name"], e["count"]) for e in emus])
        log_file.close()
        return

    mutex = single_instance()
    if mutex is None:
        log("another arcade is already running")
        return

    touch_marker(log)
    settings = load_settings(log)
    keyboard_mouse = bool(settings.get("keyboard_mouse"))
    arcade_vk = int(settings.get("arcade_key_vk") or DEFAULT_ARCADE_VK)
    global OUT_W, OUT_H, CAP_W, CAP_H, GAME_EXES, GAME_ROOT
    configured_exe = str(settings.get("game_exe") or "").strip()
    if configured_exe:
        GAME_EXES = [os.path.basename(configured_exe)]
    configured_root = str(settings.get("game_root") or "").strip()
    if configured_root and os.path.isdir(configured_root):
        GAME_ROOT = configured_root
    OUT_W, OUT_H = find_game_resolution(log)
    CAP_W, CAP_H = EMU_W, EMU_H
    log("arcade output resolution: {}x{}; settings: {}; arcade key: {:#x}".format(
        OUT_W, OUT_H, settings.get("arcade_key", "F7"), arcade_vk))

    emulators = load_emulators(log)
    for e in emulators:
        e["games"] = find_games(e)
        e["count"] = len(e["games"])

    out = FrameOut(log, OUT_W, OUT_H)
    fullscreen = FullscreenMirror(log)
    music = Music(MUSIC_FILE, log)
    video = make_background(BG_FILE, log)

    mode = "emulators"
    emu_sel = 0
    game_sel = 0
    proc = None
    active_emu = None
    active_game = None
    capture = None
    auto_fullscreen = False

    mouse = None
    if _MouseInput is not None:
        try:
            mouse = _MouseInput(log)
        except Exception as exc:
            log("arcade mouse unavailable: {}".format(exc))
            mouse = None
    mouse_x = W / 2.0
    mouse_y = H / 2.0
    mouse_seen_at = 0.0
    mouse_in_menu = False
    mouse_cursor_visible = False
    last_cursor_send = 0.0
    arcade_base = None
    arcade_frame = None
    arcade_cursor_box = None
    hover_candidate = None
    hover_since = 0.0
    hover_allowed = False

    send_gap = 1.0 / video.rate if (video.ok and video.rate) else REFRESH_MS / 1000.0
    last_send = 0.0
    last_file = 0.0
    last_arcade_img = None
    tv_external = False
    last_keepalive = 0.0

    tv_log = os.path.join(GAME_ROOT, "logs", "custom-radio.log")
    if not os.path.isfile(tv_log):
        tv_log = None
    try:
        tv_log_pos = os.path.getsize(tv_log) if tv_log else None
    except OSError:
        tv_log = None
        tv_log_pos = None
    last_tv_log_check = 0.0
    youtube_tv_closed = False
    last_youtube_alive_check = 0.0

    def youtube_should_exit():
        """Called from the ViceTube app: true when the TV page or the game closed."""
        nonlocal tv_log_pos, last_tv_log_check, youtube_tv_closed, last_youtube_alive_check
        now = time.monotonic()
        if now - last_youtube_alive_check >= 1.0:
            last_youtube_alive_check = now
            if not game_alive():
                log("game process is gone")
                return True
        if tv_log is not None and now - last_tv_log_check >= 0.25:
            last_tv_log_check = now
            try:
                size = os.path.getsize(tv_log)
                if tv_log_pos is None or size < tv_log_pos:
                    tv_log_pos = size
                elif size > tv_log_pos:
                    with open(tv_log, "rb") as f:
                        f.seek(tv_log_pos)
                        data = f.read(min(size - tv_log_pos, 1048576))
                    tv_log_pos += len(data)
                    if b"picture refresh stopped" in data:
                        log("TV page closed; stopping ViceTube")
                        youtube_tv_closed = True
                        return True
            except Exception:
                pass
        return False

    def compose_arcade():
        """Current arcade screen over the next video frame (static background if no video)."""
        if mode == "emulators":
            ov = overlay_for(
                ("emulators", emu_sel, len(emulators), tuple(e.get("count", 0) for e in emulators)),
                lambda: draw_emulators(overlay_base(), emulators, emu_sel),
            )
        else:
            emu = emulators[emu_sel]
            games = emu["games"]
            res = resume_state(games[game_sel], emu) is not None if games else False
            ov = overlay_for(
                ("games", emu["name"], emu.get("roms"), game_sel_key(games), game_sel, res),
                lambda: draw_arcade(overlay_base(), emu, games, game_sel, res),
            )
        bg = video.frame() if video.ok else None
        return Image.alpha_composite(bg if bg is not None else background(), ov)

    def cursor_visible_now(now):
        return (mouse is not None and mode in ("emulators", "games")
                and mouse_seen_at > 0.0 and now - mouse_seen_at <= MOUSE_IDLE_SECONDS)

    def send_arcade(now):
        nonlocal last_send, last_file, last_arcade_img
        nonlocal arcade_base, arcade_frame, arcade_cursor_box
        last_send = now
        img = compose_arcade()
        last_arcade_img = img
        base = out.prepare(img)
        arcade_base = base
        frame = base.copy()
        arcade_frame = frame
        arcade_cursor_box = None
        if cursor_visible_now(now) and _blend_cursor is not None:
            arcade_cursor_box = _blend_cursor(frame, (mouse_x, mouse_y))
        write_file = (not video.ok) or (now - last_file >= 0.9)
        if write_file:
            last_file = now
        out.send_array(frame, write_file=write_file)

    def send_cursor_frame(now):
        """Redraw only the pointer over the last arcade picture (fast, same as ViceTube)."""
        nonlocal arcade_cursor_box
        if arcade_base is None or arcade_frame is None:
            send_arcade(now)
            return
        frame = arcade_frame
        base = arcade_base
        if arcade_cursor_box is not None:
            x0, y0, x1, y1 = arcade_cursor_box
            frame[y0:y1, x0:x1] = base[y0:y1, x0:x1]
            arcade_cursor_box = None
        if cursor_visible_now(now) and _blend_cursor is not None:
            arcade_cursor_box = _blend_cursor(frame, (mouse_x, mouse_y))
        out.send_array(frame, write_file=False)

    def select_arcade(idx, source, now):
        """Choose one emulator or game card and redraw the arcade picture."""
        nonlocal emu_sel, game_sel, last_sel_change
        if mode == "emulators":
            emu_sel = idx
            log("selected emulator {} {} ({})".format(emu_sel, emulators[emu_sel]["name"], source))
        else:
            game_sel = idx
            log("selected {} {} ({})".format(
                game_sel, emulators[emu_sel]["games"][game_sel]["title"], source))
        last_sel_change = now
        send_arcade(now)

    def send_keepalive(now=None):
        """Keep the TV picture and pad hold alive while an emulator starts."""
        nonlocal last_send, last_file
        if last_arcade_img is None:
            return
        now = time.monotonic() if now is None else now
        last_send = now
        last_file = now
        out.send(last_arcade_img, write_file=True)

    send_arcade(time.monotonic())
    music.play()
    log("arcade started: {} emulators".format(len(emulators)))

    prev = 0
    buttons = 0
    cand_buttons = 0
    cand_since = time.monotonic()
    stick_latched = False
    last_refresh = time.monotonic()
    last_game_check = 0.0
    last_sel_change = 0.0
    combo_since = None
    back_since = None
    last_music_tick = 0.0
    last_marker = time.monotonic()
    seen_cover_version = 0
    prev_keys = read_keyboard()
    prev_hotkey = key_down(arcade_vk)

    try:
        while True:
            now = time.monotonic()
            if now - last_marker >= 0.5:
                last_marker = now
                touch_marker()

            # A cover finished downloading in the background: redraw with it.
            with _COVER_LOCK:
                cover_version = _COVER_VERSION
            if cover_version != seen_cover_version:
                seen_cover_version = cover_version
                _COVERS.clear()
                _OVERLAYS.clear()
                if mode in ("emulators", "games"):
                    send_arcade(now)

            # The TV page closed: stop and clean up, even if the emulator is still running.
            if tv_log is not None and now - last_tv_log_check >= 0.25:
                last_tv_log_check = now
                try:
                    size = os.path.getsize(tv_log)
                    if tv_log_pos is None or size < tv_log_pos:
                        tv_log_pos = size
                    elif size > tv_log_pos:
                        with open(tv_log, "rb") as f:
                            f.seek(tv_log_pos)
                            data = f.read(min(size - tv_log_pos, 1048576))
                        tv_log_pos += len(data)
                        if b"picture refresh stopped" in data:
                            log("TV page closed; stopping arcade")
                            if capture is not None:
                                capture.stop()
                                capture = None
                            if mode == "game" and proc is not None and proc.poll() is None:
                                close_emulator(proc, log, active_emu, active_game)
                                proc = None
                                active_emu = None
                                active_game = None
                            strip_live(log)
                            return
                except Exception:
                    pass

            # The game closed: close the emulator too and stop.
            if now - last_game_check >= 1.0:
                last_game_check = now
                if not game_alive():
                    log("game process is gone")
                    if mode == "game" and proc is not None and proc.poll() is None:
                        close_emulator(proc, log, active_emu, active_game)
                        active_emu = None
                        active_game = None
                    if capture is not None:
                        capture.stop()
                        capture = None
                    strip_live(log)
                    return

            g = pad()
            raw_buttons = int(g.wButtons) if g is not None else 0
            # D-pad contacts bounce for a few milliseconds: accept a button state
            # only after it stays the same for 20 ms.
            if raw_buttons != cand_buttons:
                cand_buttons = raw_buttons
                cand_since = now
            elif now - cand_since >= 0.020:
                buttons = cand_buttons
            lt = int(g.bLeftTrigger) if g is not None else 0
            lx = int(g.sThumbLX) if g is not None else 0
            pressed = buttons & ~prev

            # Keyboard controls: arrows or A/D choose, Enter/Space opens, Shift+Enter starts fresh,
            # Backspace/Esc goes back. The chosen hotkey closes a running emulator and opens the arcade.
            cur_keys = read_keyboard()
            new_keys = cur_keys - prev_keys
            kb_enter = ("enter" in new_keys or "space" in new_keys) and "shift" not in cur_keys
            kb_fresh = "enter" in new_keys and "shift" in cur_keys
            kb_back = "escape" in new_keys or "back" in new_keys
            kb_left = "left" in new_keys or "a" in new_keys
            kb_right = "right" in new_keys or "d" in new_keys
            hotkey_now = key_down(arcade_vk)
            hotkey_pressed = hotkey_now and not prev_hotkey
            prev_hotkey = hotkey_now
            prev_keys = cur_keys

            # Mouse on the menu pages: move a drawn pointer, click cards, Back side button.
            in_menu = mode in ("emulators", "games")
            if in_menu and not mouse_in_menu:
                if mouse is not None:
                    mouse.drain()
                mouse_in_menu = True
                hover_candidate = None
                hover_allowed = False
            elif not in_menu and mouse_in_menu:
                mouse_in_menu = False
                hover_candidate = None
                hover_allowed = False
            mclick = False
            mmoved = False
            mback_now = False
            if mouse is not None and in_menu:
                mouse_x, mouse_y, mclick, mmoved = mouse.mouse()
                mback_now = bool(getattr(mouse, "back_pressed", False))
                if mmoved:
                    hover_allowed = True
                if mmoved or mclick or mback_now:
                    mouse_seen_at = now
            cursor_wanted = (mouse is not None and in_menu and mouse_seen_at > 0.0
                             and now - mouse_seen_at <= MOUSE_IDLE_SECONDS)
            if cursor_wanted != mouse_cursor_visible:
                mouse_cursor_visible = cursor_wanted
                if in_menu:
                    send_cursor_frame(now)
            if (in_menu and mouse is not None and mmoved and cursor_wanted
                    and now - last_cursor_send >= 0.008):
                last_cursor_send = now
                send_cursor_frame(now)

            if mode in ("emulators", "games"):
                # keep the TV mod serving the picture (it holds the game's pad while it serves);
                # with a video background this sends a new picture on every video frame
                if now - last_send >= send_gap:
                    if video.ok and video.rate:
                        send_arcade(now)
                    elif arcade_frame is not None:
                        # Still background: resend the last picture without rebuilding it.
                        last_send = now
                        write_file = (not video.ok) or (now - last_file >= 0.9)
                        if write_file:
                            last_file = now
                        out.send_array(arcade_frame, write_file=write_file)
                    else:
                        send_arcade(now)
                if now - last_music_tick >= 0.5:
                    last_music_tick = now
                    if music.tick():
                        video.restart()

                items = emulators if mode == "emulators" else emulators[emu_sel]["games"]
                sel = emu_sel if mode == "emulators" else game_sel

                # Any controller or keyboard input stops pointer-hover cycling until the mouse moves again.
                if (pressed & (LEFT | RIGHT | LB | RB | A | B | X_BTN)
                        or kb_enter or kb_fresh or kb_back or kb_left or kb_right
                        or abs(lx) > 22000):
                    hover_allowed = False
                    hover_candidate = None

                # thumbstick: one step per push; it must come back near the centre before the next step
                if abs(lx) < 9000:
                    stick_latched = False

                if items:
                    move, source = 0, ""
                    d = dpad_move(pressed, buttons)
                    if kb_left and not kb_right:
                        move, source = -1, "keyboard left"
                    elif kb_right and not kb_left:
                        move, source = 1, "keyboard right"
                    elif d:
                        move, source = d, ("d-pad left" if d < 0 else "d-pad right")
                    elif pressed & LB:
                        move, source = -(len(items) - 1), "LB"
                    elif pressed & RB:
                        move, source = len(items) - 1, "RB"
                    elif now - last_sel_change >= 0.12:
                        if lx < -22000 and not stick_latched:
                            move, source, stick_latched = -1, "stick left", True
                        elif lx > 22000 and not stick_latched:
                            move, source, stick_latched = 1, "stick right", True
                    if (pressed & (LEFT | RIGHT)) and (buttons & LEFT) and (buttons & RIGHT):
                        log("d-pad left+right both down; ignored (buttons {:#06x})".format(buttons))
                    if move:
                        new_sel = min(max(sel + move, 0), len(items) - 1)
                        if new_sel != sel:
                            sel = new_sel
                            last_sel_change = now
                            if mode == "emulators":
                                emu_sel = sel
                                log("selected emulator {} {} ({}, buttons {:#06x})".format(
                                    emu_sel, emulators[emu_sel]["name"], source, buttons))
                            else:
                                game_sel = sel
                                log("selected {} {} ({}, buttons {:#06x})".format(
                                    game_sel, items[game_sel]["title"], source, buttons))
                            send_arcade(now)

                # Hover a side card: after a short moment it jumps to the middle with the pink glow.
                # Keeping the pointer at the side cycles through the cards; moving to the middle
                # stops the cycle so a click opens the centre card.
                if hover_allowed and items and cursor_wanted:
                    hit = arcade_hit(mouse_x, mouse_y, mode, emulators, emu_sel, game_sel)
                    hover_idx = hit[0] if hit is not None else None
                    if hover_idx is not None and hover_idx != sel:
                        if hover_candidate != hover_idx:
                            hover_candidate = hover_idx
                            hover_since = now
                        elif now - hover_since >= HOVER_SELECT_DELAY:
                            select_arcade(hover_idx, "mouse hover", now)
                            sel = hover_idx
                            hover_candidate = None
                            hover_since = now
                    else:
                        hover_candidate = None
                else:
                    hover_candidate = None

                mouse_open = False
                if items and mclick:
                    hover_candidate = None
                    hit = arcade_hit(mouse_x, mouse_y, mode, emulators, emu_sel, game_sel)
                    if hit is not None:
                        hit_idx = hit[0]
                        if hit_idx != sel:
                            sel = hit_idx
                            hover_allowed = False
                            select_arcade(hit_idx, "mouse", now)
                        else:
                            mouse_open = True

                if items and (pressed & A or pressed & X_BTN or kb_enter or kb_fresh or mouse_open):
                    if mode == "emulators":
                        if emulators[emu_sel].get("kind") == "youtube":
                            if YoutubeApp is None:
                                log("ViceTube module is missing")
                            else:
                                log("opening ViceTube")
                                music.stop()
                                youtube_tv_closed = False
                                exit_to_game = False
                                try:
                                    app = YoutubeApp(out, log, keyboard_mouse, arcade_vk,
                                                     key_down, touch_marker, youtube_should_exit,
                                                     fullscreen=fullscreen)
                                    exit_to_game = bool(app.run())
                                except Exception as exc:
                                    log("ViceTube failed: {}".format(exc))
                                if exit_to_game or youtube_tv_closed or not game_alive():
                                    log("ViceTube closed: back to the game page")
                                    strip_live(log)
                                    return
                                music.play()
                                video.restart()
                                mode = "emulators"
                                prev = buttons
                                prev_keys = read_keyboard()
                                prev_hotkey = key_down(arcade_vk)
                                combo_since = None
                                back_since = None
                                last_sel_change = time.monotonic()
                                send_arcade(time.monotonic())
                                if mouse is not None:
                                    mouse.drain()
                                mouse_seen_at = 0.0
                                hover_candidate = None
                                hover_allowed = False
                        else:
                            mode = "games"
                            game_sel = 0
                            send_arcade(now)
                            log("emulator {} {}: {} games".format(emu_sel, emulators[emu_sel]["name"],
                                                                  emulators[emu_sel]["count"]))
                    else:
                        emu = emulators[emu_sel]
                        game = emu["games"][game_sel]
                        music.stop()
                        use_resume = bool(pressed & A) or kb_enter or mouse_open
                        play_emu = emu
                        if emu.get("kind") == "tv" and not emu.get("args") and keyboard_mouse:
                            official = find_official_pcsx2(emu, emulators)
                            if official:
                                play_emu = dict(emu)
                                play_emu.update({
                                    "exe": official,
                                    "kind": "window",
                                    "pcsx2": True,
                                    "cwd": os.path.dirname(official),
                                })
                                log("keyboard/mouse mode: using official PCSX2 window capture instead of PS2TV")
                            else:
                                log("keyboard/mouse mode: PS2TV's hidden window cannot receive keyboard input and official PCSX2 was not found")
                        apply_emulator_resolution(play_emu, OUT_W, OUT_H, log)
                        proc = launch(play_emu, game, use_resume, log)
                        xemu_fullscreen = (os.path.basename(str(play_emu.get("exe") or "")).lower()
                                            == "xemu.exe"
                                            and play_emu.get("start_fullscreen", True) is not False)
                        if xemu_fullscreen and proc is not None:
                            fullscreen.set_active(True)
                            auto_fullscreen = True
                            log("xemu: full screen mode on by default")
                        active_emu = play_emu
                        active_game = game
                        mode = "game"
                        tv_external = False
                        last_keepalive = 0.0
                        combo_since = None
                        back_since = None
                        if play_emu.get("kind") != "tv":
                            exe_base = os.path.basename(str(play_emu.get("exe") or "")).lower()
                            is_project64 = exe_base == "project64.exe"
                            is_xemu = exe_base == "xemu.exe"
                            is_pcsx2 = bool(play_emu.get("pcsx2"))
                            size = (CAP_W, CAP_H)
                            hidden_match = None
                            hidden_exclude = None
                            if is_project64:
                                hidden_match = ("project64",)
                            elif is_xemu:
                                hidden_match = ("xemu",)
                            elif is_pcsx2:
                                # The game window title is the game name; skip the PCSX2 main window.
                                hidden_exclude = ("pcsx2",)
                            capture = WindowCapture(proc.pid, out, log, size,
                                                   auto_crop=bool(play_emu.get("auto_crop")),
                                                   foreground=keyboard_mouse,
                                                   hidden_start=is_project64 or is_xemu or is_pcsx2,
                                                   hidden_match=hidden_match,
                                                   hidden_exclude=hidden_exclude,
                                                   keepalive=send_keepalive)
                            if not (capture.hwnd and capture.start()):
                                show_process_windows(proc.pid)
                                log("capture unavailable; the emulator window stays visible")
                                capture = None
                        log("play (resume={}, controls={})".format(
                            bool(use_resume and resume_state(game, play_emu)),
                            "keyboard/mouse" if keyboard_mouse else "controller"))
                elif pressed & B or kb_back or mback_now:
                    if mode == "games":
                        mode = "emulators"
                        send_arcade(now)
                        log("back to the emulators")
                    else:
                        log("back to the game page")
                        strip_live(log)
                        return
            else:
                # mode == "game": the emulator sends the TV picture itself, or the capture does.
                if proc is None or proc.poll() is not None:
                    log("emulator ended")
                    if active_emu is not None and active_game is not None and autosave_kind(active_emu) == "xemu":
                        _xemu_finish_autosave(active_emu, active_game, log)
                    if capture is not None:
                        capture.stop()
                        capture = None
                    if auto_fullscreen:
                        fullscreen.set_active(False)
                        auto_fullscreen = False
                        log("xemu: full screen mode off")
                    proc = None
                    active_emu = None
                    active_game = None
                    mode = "games"
                    send_arcade(now)
                    music.play()
                    video.restart()
                    combo_since = None
                    back_since = None
                elif hotkey_pressed:
                    # Keyboard arcade key while an emulator runs: close it and show the arcade again.
                    log("arcade key pressed: closing emulator and showing the arcade")
                    if capture is not None:
                        capture.stop()
                        capture = None
                    if auto_fullscreen:
                        fullscreen.set_active(False)
                        auto_fullscreen = False
                        log("xemu: full screen mode off")
                    close_emulator(proc, log, active_emu, active_game)
                    proc = None
                    active_emu = None
                    active_game = None
                    mode = "games"
                    combo_since = None
                    back_since = None
                    send_arcade(time.monotonic())
                    music.play()
                    video.restart()
                else:
                    # While the emulator starts, keep sending the arcade so the TV holds the pad.
                    if emulators[emu_sel].get("kind") == "tv":
                        if not tv_external:
                            cur_seq = out.current_seq()
                            if cur_seq is not None and cur_seq != out.seq:
                                tv_external = True
                                log("emulator picture is live")
                            elif now - last_keepalive >= 0.35:
                                last_keepalive = now
                                send_keepalive(now)
                    elif capture is not None and not capture.output_ready.is_set():
                        if now - last_keepalive >= 0.35:
                            last_keepalive = now
                            send_keepalive(now)
                    # LB + RB + L3 + R3: close the emulator and go back to the game page.
                    if (buttons & LEAVE_COMBO) == LEAVE_COMBO:
                        if combo_since is None:
                            combo_since = now
                        elif (now - combo_since) * 1000.0 >= COMBO_HOLD_MS:
                            log("leave combo held (buttons {:#06x} for {:.0f} ms)".format(buttons, (now - combo_since) * 1000.0))
                            if capture is not None:
                                capture.stop()
                                capture = None
                            if auto_fullscreen:
                                fullscreen.set_active(False)
                                auto_fullscreen = False
                                log("xemu: full screen mode off")
                            close_emulator(proc, log, active_emu, active_game)
                            proc = None
                            active_emu = None
                            active_game = None
                            strip_live(log)
                            return
                    else:
                        combo_since = None
                    # LT + Down held: close the emulator (state saved) and show the arcade again.
                    if lt > 128 and (buttons & DOWN):
                        if back_since is None:
                            back_since = now
                        elif (now - back_since) * 1000.0 >= BACK_HOLD_MS:
                            log("back-to-arcade combo held")
                            if capture is not None:
                                capture.stop()
                                capture = None
                            if auto_fullscreen:
                                fullscreen.set_active(False)
                                auto_fullscreen = False
                                log("xemu: full screen mode off")
                            close_emulator(proc, log, active_emu, active_game)
                            proc = None
                            active_emu = None
                            active_game = None
                            mode = "games"
                            back_since = None
                            send_arcade(time.monotonic())
                            music.play()
                            video.restart()
                    else:
                        back_since = None

            prev = buttons
            time.sleep(0.005)
    finally:
        try:
            if capture is not None:
                capture.stop()
        except Exception:
            pass
        try:
            fullscreen.close()
        except Exception:
            pass
        try:
            music.close()
        except Exception:
            pass
        try:
            os.remove(MARKER_FILE)
        except Exception:
            pass
        try:
            log_file.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
