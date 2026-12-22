"""
TypeFix — Lightweight System-Wide Spelling Auto-Correct & Grammar Fixer for Windows.

Features:
  1. Live Spelling Auto-Correct (offline, <1ms via SymSpell) as you type anywhere on Windows.
  2. Full Grammar & Spelling Hotkey Fixer (LanguageTool API with offline spell fallback):
       - Ctrl+Alt+G : Fix selected text (or current line if nothing is selected)
       - Ctrl+Alt+A : Fix all text in the active text box / message
       - Ctrl+Alt+Z : Undo last live auto-correction and add original word to custom dictionary
  3. System Tray controls: toggle live autocorrect, language (US/UK/Auto), dev-app exclusion,
     custom dictionary editor, Windows startup toggle, and notifications.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import importlib.resources as importlib_resources
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from PIL import Image, ImageDraw, ImageFont
import pyperclip
from pynput import keyboard, mouse
import pystray
from symspellpy import SymSpell, Verbosity

# ---------------------------------------------------------------------------
# Paths & Constants
# ---------------------------------------------------------------------------

APP_NAME = "TypeFix"
APP_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / APP_NAME
CONFIG_PATH = APP_DIR / "config.json"
USER_WORDS_PATH = APP_DIR / "user_words.txt"
LOG_PATH = APP_DIR / "typefix.log"

STARTUP_DIR = (
    Path(os.environ.get("APPDATA", Path.home()))
    / "Microsoft"
    / "Windows"
    / "Start Menu"
    / "Programs"
    / "Startup"
)
STARTUP_LNK = STARTUP_DIR / f"{APP_NAME}.lnk"

MAGIC_EXTRA_INFO = 0x54595046  # "TYPF" marker for synthetic SendInput events
MUTEX_NAME = "Global\\TypeFix_SingleInstance_Mutex_v1"

LANGUAGETOOL_URL = "https://api.languagetool.org/v2/check"

DEFAULT_EXCLUDED_APPS = [
    "cmd.exe",
    "powershell.exe",
    "pwsh.exe",
    "windowsterminal.exe",
    "wt.exe",
    "conhost.exe",
    "code.exe",
    "code - insiders.exe",
    "cursor.exe",
    "devenv.exe",
    "pycharm64.exe",
    "idea64.exe",
    "clion64.exe",
    "webstorm64.exe",
    "sublime_text.exe",
    "notepad++.exe",
    "mintty.exe",
    "bash.exe",
    "wsl.exe",
    "ubuntu.exe",
    "git-bash.exe",
    "putty.exe",
]

DEFAULT_CONFIG = {
    "live_autocorrect": True,
    "pause_in_dev_apps": True,
    "notifications": True,
    "language": "en-US",
    "excluded_apps": DEFAULT_EXCLUDED_APPS,
}

# High-confidence common typos & contractions (checked before SymSpell)
COMMON_TYPOS = {
    "teh": "the",
    "adn": "and",
    "nad": "and",
    "waht": "what",
    "taht": "that",
    "thier": "their",
    "tehir": "their",
    "recieve": "receive",
    "recieved": "received",
    "seperate": "separate",
    "seperated": "separated",
    "definately": "definitely",
    "definitly": "definitely",
    "occured": "occurred",
    "occuring": "occurring",
    "gramatical": "grammatical",
    "grammer": "grammar",
    "speling": "spelling",
    "tommorow": "tomorrow",
    "tomorow": "tomorrow",
    "becuase": "because",
    "becasue": "because",
    "beacuse": "because",
    "wierd": "weird",
    "freind": "friend",
    "freinds": "friends",
    "untill": "until",
    "wich": "which",
    "whcih": "which",
    "peopel": "people",
    "poeple": "people",
    "beleive": "believe",
    "acheive": "achieve",
    "goverment": "government",
    "enviroment": "environment",
    "helo": "hello",
    "writting": "writing",
    "mistke": "mistake",
    "mistkes": "mistakes",
    "accomodate": "accommodate",
    "adress": "address",
    "agressive": "aggressive",
    "alot": "a lot",
    "aparent": "apparent",
    "arguement": "argument",
    "assasinate": "assassinate",
    "basicly": "basically",
    "begining": "beginning",
    "buisness": "business",
    "calender": "calendar",
    "cemetary": "cemetery",
    "collegue": "colleague",
    "comming": "coming",
    "commitee": "committee",
    "completly": "completely",
    "concious": "conscious",
    "curiousity": "curiosity",
    "dissapear": "disappear",
    "dissapoint": "disappoint",
    "embarass": "embarrass",
    "existance": "existence",
    "familar": "familiar",
    "finaly": "finally",
    "foriegn": "foreign",
    "fourty": "forty",
    "foward": "forward",
    "futher": "further",
    "gaurd": "guard",
    "glamourous": "glamorous",
    "gratefull": "grateful",
    "happend": "happened",
    "harrass": "harass",
    "humourous": "humorous",
    "immediatly": "immediately",
    "independant": "independent",
    "interupt": "interrupt",
    "irresistable": "irresistible",
    "knowlege": "knowledge",
    "liason": "liaison",
    "maintainance": "maintenance",
    "millenium": "millennium",
    "neccessary": "necessary",
    "necesary": "necessary",
    "noticable": "noticeable",
    "ocassion": "occasion",
    "persistant": "persistent",
    "pharoah": "pharaoh",
    "peice": "piece",
    "politican": "politician",
    "posession": "possession",
    "prefered": "preferred",
    "propoganda": "propaganda",
    "publically": "publicly",
    "realy": "really",
    "refered": "referred",
    "religous": "religious",
    "rember": "remember",
    "remeber": "remember",
    "resistence": "resistance",
    "sence": "sense",
    "seige": "siege",
    "succesful": "successful",
    "sucessful": "successful",
    "supercede": "supersede",
    "suprise": "surprise",
    "tatoo": "tattoo",
    "tendancy": "tendency",
    "therefor": "therefore",
    "threshhold": "threshold",
    "tounge": "tongue",
    "truely": "truly",
    "unforseen": "unforeseen",
    "unfortunatly": "unfortunately",
    "vaccum": "vacuum",
    "whereever": "wherever",
    "wether": "whether",
    "dont": "don't",
    "cant": "can't",
    "wont": "won't",
    "didnt": "didn't",
    "doesnt": "doesn't",
    "isnt": "isn't",
    "arent": "aren't",
    "wasnt": "wasn't",
    "werent": "weren't",
    "havent": "haven't",
    "hasnt": "hasn't",
    "hadnt": "hadn't",
    "couldnt": "couldn't",
    "wouldnt": "wouldn't",
    "shouldnt": "shouldn't",
    "youre": "you're",
    "theyre": "they're",
    "thats": "that's",
    "whats": "what's",
    "whos": "who's",
    "hes": "he's",
    "shes": "she's",
    "ive": "I've",
    "im": "I'm",
    "id": "I'd",
    "ill": "I'll",  # note: skipped if ambiguous below? Keep safe!
}
# Remove words that are also valid English words ("ill", "id") from forced typo map
COMMON_TYPOS.pop("ill", None)
COMMON_TYPOS.pop("id", None)

# Modern tech, chat, and regional terms that should NEVER be auto-corrected
BUILTIN_ALLOWLIST = {
    "autocorrect", "whatsapp", "chatgpt", "openai", "gemini", "claude", "github",
    "gitlab", "vscode", "python", "javascript", "typescript", "golang", "rust",
    "kotlin", "swift", "flutter", "react", "nextjs", "nodejs", "docker", "linux",
    "ubuntu", "windows", "macos", "android", "iphone", "ipad", "wifi", "bluetooth",
    "nust", "seecs", "pakistan", "islamabad", "karachi", "lahore", "rawalpindi",
    "peshawar", "quetta", "multan", "faisalabad", "urdu", "assalam", "walaikum",
    "salam", "inshallah", "mashallah", "alhamdulillah", "bhai", "yaar", "acha",
    "theek", "haan", "nahi", "kya", "bhai", "bro", "bruh", "lol", "lmao", "rofl",
    "haha", "hahaha", "hehe", "btw", "idk", "tbh", "fyi", "asap", "pls", "plz",
    "thx", "ty", "np", "gg", "omg", "smh", "imo", "imho", "rn", "irl", "dm", "dms",
    "pm", "ok", "okay", "yup", "yep", "nope", "nah", "gonna", "wanna", "gotta",
    "kinda", "sorta", "pdf", "pdfs", "docx", "pptx", "xlsx", "csv", "json", "yaml",
    "sql", "html", "css", "api", "apis", "url", "urls", "app", "apps", "pc", "pcs",
    "os", "ai", "ml", "ui", "ux", "gpu", "cpu", "ram", "ssd", "hdd", "usb", "hdmi",
    "email", "emails", "login", "logout", "signup", "username", "password", "passkey",
    "screenshot", "screenshots", "keyboard", "touchpad", "laptop", "desktop",
    "smartphone", "dropdown", "checkbox", "toolbar", "hotkey", "hotkeys", "clipboard",
    "installer", "uninstaller", "backend", "frontend", "fullstack", "workflow",
    "workflows", "dataset", "datasets", "chatbot", "blockchain", "podcast", "podcasts",
    "vlog", "tiktok", "instagram", "insta", "youtube", "linkedin", "discord",
    "telegram", "spotify", "netflix", "notion", "obsidian", "figma", "canva",
    "grammarly", "languagetool", "typefix", "lms", "cgpa", "gpa", "quiz", "quizzes",
    "midterm", "midterms", "syllabus", "viva", "lab", "labs", "prof", "ta", "tas",
}

BOUNDARY_CHARS = {" ", ",", ".", ";", ":", "!", "?"}


# ---------------------------------------------------------------------------
# Logging Setup
# ---------------------------------------------------------------------------

def setup_logging() -> logging.Logger:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(APP_NAME)
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = RotatingFileHandler(
            LOG_PATH, maxBytes=512 * 1024, backupCount=2, encoding="utf-8"
        )
        fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
        handler.setFormatter(fmt)
        logger.addHandler(handler)
    return logger


LOG = setup_logging()


# ---------------------------------------------------------------------------
# Win32 Helpers (SendInput, Foreground Process, Single-Instance Mutex)
# ---------------------------------------------------------------------------

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

EXTENDED_VKS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E}

VK_BACK = 0x08
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_HOME = 0x24
VK_RIGHT = 0x27
VK_A = 0x41
VK_C = 0x43
VK_V = 0x56
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU = 0xA4
VK_RMENU = 0xA5

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _anonymous_ = ("_union",)
    _fields_ = [
        ("type", wintypes.DWORD),
        ("_union", _INPUT_UNION),
    ]


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
user32.GetAsyncKeyState.restype = wintypes.SHORT

kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.QueryFullProcessImageNameW.argtypes = (
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
)
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
kernel32.CreateMutexW.restype = wintypes.HANDLE


def acquire_single_instance_mutex() -> int | None:
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if not handle:
        return None
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(handle)
        return None
    return handle


def get_foreground_info() -> tuple[int, str]:
    """Return (hwnd, lowercase exe basename) for the active Windows foreground window."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return 0, ""
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return int(hwnd), ""
    hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not hproc:
        return int(hwnd), ""
    try:
        buf = ctypes.create_unicode_buffer(512)
        size = wintypes.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
            return int(hwnd), os.path.basename(buf.value).lower()
    finally:
        kernel32.CloseHandle(hproc)
    return int(hwnd), ""


class Win32Input:
    """Fast, reliable Win32 SendInput wrapper tagged with MAGIC_EXTRA_INFO."""

    @staticmethod
    def _send(events: list[INPUT]) -> None:
        if not events:
            return
        arr = (INPUT * len(events))(*events)
        user32.SendInput(len(events), arr, ctypes.sizeof(INPUT))

    @staticmethod
    def _vk_event(vk: int, key_up: bool = False) -> INPUT:
        flags = (KEYEVENTF_KEYUP if key_up else 0) | (KEYEVENTF_EXTENDEDKEY if vk in EXTENDED_VKS else 0)
        return INPUT(
            type=INPUT_KEYBOARD,
            ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=MAGIC_EXTRA_INFO),
        )

    @staticmethod
    def _unicode_events(text: str) -> list[INPUT]:
        events: list[INPUT] = []
        for ch in text:
            code = ord(ch)
            events.append(
                INPUT(
                    type=INPUT_KEYBOARD,
                    ki=KEYBDINPUT(
                        wVk=0,
                        wScan=code,
                        dwFlags=KEYEVENTF_UNICODE,
                        time=0,
                        dwExtraInfo=MAGIC_EXTRA_INFO,
                    ),
                )
            )
            events.append(
                INPUT(
                    type=INPUT_KEYBOARD,
                    ki=KEYBDINPUT(
                        wVk=0,
                        wScan=code,
                        dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP,
                        time=0,
                        dwExtraInfo=MAGIC_EXTRA_INFO,
                    ),
                )
            )
        return events

    @classmethod
    def send_backspaces_and_text(cls, backspace_count: int, text: str) -> None:
        events: list[INPUT] = []
        for _ in range(backspace_count):
            events.append(cls._vk_event(VK_BACK, False))
            events.append(cls._vk_event(VK_BACK, True))
        events.extend(cls._unicode_events(text))
        cls._send(events)

    @classmethod
    def send_combo(cls, modifier_vk: int, key_vk: int) -> None:
        cls._send(
            [
                cls._vk_event(modifier_vk, False),
                cls._vk_event(key_vk, False),
                cls._vk_event(key_vk, True),
                cls._vk_event(modifier_vk, True),
            ]
        )

    @classmethod
    def send_key(cls, key_vk: int) -> None:
        cls._send([cls._vk_event(key_vk, False), cls._vk_event(key_vk, True)])

    @classmethod
    def wait_modifiers_released(cls, timeout: float = 0.6) -> None:
        """Wait until physical Ctrl/Alt/Shift keys are released so hotkeys don't interfere."""
        watched = (
            VK_CONTROL, VK_LCONTROL, VK_RCONTROL,
            VK_MENU, VK_LMENU, VK_RMENU,
            VK_SHIFT, VK_LSHIFT, VK_RSHIFT,
        )
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in watched):
                break
            time.sleep(0.015)
        # Ensure clean logical key-up state for modifiers before synthetic shortcuts
        cls._send([cls._vk_event(vk, True) for vk in watched])
        time.sleep(0.02)


# ---------------------------------------------------------------------------
# Spelling & Grammar Engines
# ---------------------------------------------------------------------------

def preserve_case(original: str, corrected: str) -> str:
    """Match capitalization style of original word onto corrected word."""
    if not original or not corrected:
        return corrected
    # Keep contractions starting with uppercase I ("I'm", "I've")
    if corrected.startswith("I'") or corrected == "I":
        return corrected
    if original.isupper() and len(original) > 1:
        return corrected.upper()
    if original[0].isupper():
        return corrected[0].upper() + corrected[1:]
    return corrected


class SpellEngine:
    """Fast (<1ms) offline spelling engine backed by SymSpell + custom allowlist."""

    def __init__(self, user_words_path: Path):
        self.user_words_path = user_words_path
        self.sym = SymSpell(max_dictionary_edit_distance=2, prefix_length=7)
        dict_path = importlib_resources.files("symspellpy") / "frequency_dictionary_en_82_765.txt"
        self.sym.load_dictionary(str(dict_path), term_index=0, count_index=1)
        self.user_words: set[str] = set()
        self.load_user_words()

    def load_user_words(self) -> None:
        if not self.user_words_path.exists():
            self.user_words_path.write_text(
                "# TypeFix Custom Dictionary — add one word per line to never auto-correct it.\n",
                encoding="utf-8",
            )
        words: set[str] = set()
        for line in self.user_words_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            w = line.strip().lower()
            if w and not w.startswith("#"):
                words.add(w)
        self.user_words = words

    def add_user_word(self, word: str) -> None:
        clean = word.strip().lower()
        if not clean or clean in self.user_words:
            return
        self.user_words.add(clean)
        with self.user_words_path.open("a", encoding="utf-8") as f:
            f.write(f"{clean}\n")

    def suggest_live(self, word: str, at_sentence_start: bool = False) -> str | None:
        """
        Return a high-confidence spelling replacement for live auto-correct, or None.
        Conservative by design to avoid annoying false positives.
        """
        if not word or len(word) < 2:
            return None
        # Skip words containing digits or weird symbols
        if not re.fullmatch(r"[A-Za-z]+(?:'[A-Za-z]+)?", word):
            return None
        # Skip ALL CAPS acronyms (e.g., NUST, HTML, API)
        if len(word) >= 2 and word.isupper():
            return None
        # Skip CamelCase / mixed-case identifiers (e.g., myVar, iPhone)
        if any(c.isupper() for c in word[1:]):
            return None

        lower = word.lower()

        # Respect user dictionary and modern allowlist
        if lower in self.user_words or lower in BUILTIN_ALLOWLIST:
            return None

        # 1. Explicit high-confidence common typos & contractions
        if lower in COMMON_TYPOS:
            fixed = preserve_case(word, COMMON_TYPOS[lower])
            return fixed if fixed != word else None

        # Don't guess on very short words (< 4 chars) beyond COMMON_TYPOS
        if len(lower) < 4:
            return None

        # Skip contractions/possessives in SymSpell (SymSpell dictionary strips apostrophes)
        if "'" in lower:
            return None

        # Check exact dictionary hit first
        exact = self.sym.lookup(lower, Verbosity.TOP, max_edit_distance=0)
        if exact:
            return None

        # Skip mid-sentence capitalized proper nouns (likely people/place names)
        if word[0].isupper() and not at_sentence_start:
            return None

        # 2. SymSpell lookup
        max_dist = 2 if len(lower) >= 6 else 1
        suggestions = self.sym.lookup(lower, Verbosity.CLOSEST, max_edit_distance=max_dist)
        if not suggestions:
            return None

        top = suggestions[0]
        if top.term == lower:
            return None

        # Confidence gates to prevent false corrections
        if top.distance == 1:
            if top.count < 500_000:
                return None
            # If there is a close second candidate with similar frequency, avoid guessing
            if len(suggestions) > 1 and suggestions[1].distance == 1:
                if suggestions[1].count * 3 > top.count:
                    return None
        elif top.distance == 2:
            # Strict gate for edit distance 2 (e.g., tommorow -> tomorrow)
            if len(lower) < 6 or top.count < 2_000_000:
                return None
            if len(suggestions) > 1 and suggestions[1].count * 5 > top.count:
                return None

        fixed = preserve_case(word, top.term)
        return fixed if fixed != word else None

    def fix_text_offline(self, text: str) -> tuple[str, int]:
        """Fallback offline spelling pass for hotkey mode when internet is unavailable."""
        fixes = 0

        def repl(match: re.Match[str]) -> str:
            nonlocal fixes
            w = match.group(0)
            sug = self.suggest_live(w, at_sentence_start=True)
            if sug and sug != w:
                fixes += 1
                return sug
            return w

        result = re.sub(r"\b[A-Za-z']+\b", repl, text)
        return result, fixes


class GrammarEngine:
    """Full spelling + grammar correction via LanguageTool public API."""

    def __init__(self, spell_engine: SpellEngine):
        self.spell_engine = spell_engine

    def fix_text(self, text: str, language: str = "en-US") -> tuple[str, int, str]:
        """
        Return (corrected_text, fix_count, source) where source is 'languagetool' or 'offline'.
        """
        if not text or not text.strip():
            return text, 0, "none"

        # Preserve exact leading/trailing whitespace
        lead_len = len(text) - len(text.lstrip())
        trail_len = len(text) - len(text.rstrip())
        leading = text[:lead_len]
        trailing = text[len(text) - trail_len :] if trail_len else ""
        core = text[lead_len : len(text) - trail_len if trail_len else len(text)]

        try:
            payload = urllib.parse.urlencode(
                {
                    "text": core,
                    "language": language,
                    "enabledOnly": "false",
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                LANGUAGETOOL_URL,
                data=payload,
                headers={"User-Agent": f"{APP_NAME}/1.0"},
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))

            matches = data.get("matches", [])
            if not matches:
                return text, 0, "languagetool"

            # Sort right-to-left so edits never shift earlier offsets
            matches.sort(key=lambda m: m.get("offset", 0), reverse=True)
            chars = list(core)
            applied = 0
            last_start = len(core) + 1

            for m in matches:
                repls = m.get("replacements") or []
                if not repls:
                    continue
                offset = int(m.get("offset", 0))
                length = int(m.get("length", 0))
                end = offset + length
                if offset < 0 or end > len(core) or end > last_start:
                    continue

                original_slice = core[offset:end]
                # Skip user-allowlisted spelling matches
                rule_cat = ((m.get("rule") or {}).get("category") or {}).get("id", "")
                if rule_cat == "TYPOS" and original_slice.lower() in (
                    self.spell_engine.user_words | BUILTIN_ALLOWLIST
                ):
                    continue

                replacement = repls[0].get("value", "")
                if replacement == original_slice:
                    continue

                chars[offset:end] = list(replacement)
                last_start = offset
                applied += 1

            fixed_core = "".join(chars)
            return leading + fixed_core + trailing, applied, "languagetool"

        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            LOG.warning("LanguageTool API unavailable (%s); falling back to offline spellcheck.", exc)
            fixed_core, applied = self.spell_engine.fix_text_offline(core)
            return leading + fixed_core + trailing, applied, "offline"


# ---------------------------------------------------------------------------
# Tray Icon Rendering & Windows Startup Shortcut
# ---------------------------------------------------------------------------

def make_tray_icon(state: str = "active") -> Image.Image:
    """Render a crisp 64x64 system tray badge ('A✓') with Pillow."""
    colors = {
        "active": ("#0F9D58", "#FFFFFF"),   # Green: active
        "paused": ("#6B7280", "#E5E7EB"),   # Gray: paused
        "busy": ("#2563EB", "#FFFFFF"),     # Blue: checking grammar
    }
    bg, fg = colors.get(state, colors["active"])
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((3, 3, 61, 61), radius=14, fill=bg)
    try:
        font = ImageFont.truetype("segoeuib.ttf", 34)
    except OSError:
        font = ImageFont.load_default()
    draw.text((13, 12), "A", fill=fg, font=font)
    # Draw crisp checkmark on bottom-right
    draw.line([(36, 40), (43, 48), (54, 30)], fill=fg, width=5, joint="curve")
    return img


def is_startup_enabled() -> bool:
    return STARTUP_LNK.exists()


def set_startup_enabled(enable: bool) -> bool:
    """Create or remove TypeFix.lnk in Windows Startup folder."""
    try:
        if not enable:
            if STARTUP_LNK.exists():
                STARTUP_LNK.unlink()
            return True

        pythonw = Path(sys.executable).with_name("pythonw.exe")
        if not pythonw.exists():
            pythonw = Path(sys.executable)
        script = Path(__file__).resolve()

        ico = APP_DIR / "typefix.ico"
        ps_cmd = (
            "$s = (New-Object -ComObject WScript.Shell).CreateShortcut("
            f"'{str(STARTUP_LNK).replace(chr(39), chr(39)*2)}');"
            f"$s.TargetPath = '{str(pythonw).replace(chr(39), chr(39)*2)}';"
            f"$s.Arguments = '\"{str(script).replace(chr(39), chr(39)*2)}\"';"
            f"$s.WorkingDirectory = '{str(APP_DIR).replace(chr(39), chr(39)*2)}';"
            + (f"$s.IconLocation = '{str(ico).replace(chr(39), chr(39)*2)}';" if ico.exists() else "")
            + "$s.Description = 'TypeFix System-Wide Spelling & Grammar Auto-Correct';"
            "$s.Save()"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd],
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return True
    except Exception as exc:
        LOG.error("Failed to toggle startup shortcut: %s", exc)
        return False


# ---------------------------------------------------------------------------
# Main Application Controller
# ---------------------------------------------------------------------------

class TypeFixApp:
    def __init__(self) -> None:
        self.config = self._load_config()
        self.spell = SpellEngine(USER_WORDS_PATH)
        self.grammar = GrammarEngine(self.spell)

        # Typing state
        self._lock = threading.Lock()
        self._word_buf: list[str] = []
        self._word_dirty = False  # True if current token includes path/URL/code chars
        self._at_sentence_start = True
        self._last_hwnd: int = 0
        self._modifiers_down: set[str] = set()
        self._injecting = False
        self._last_correction: tuple[str, str, str, float, int] | None = None

        # Background worker queue (keeps keyboard hook ultra-fast!)
        self._action_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._stop_event = threading.Event()

        # Tray icon
        self.icon_images = {
            "active": make_tray_icon("active"),
            "paused": make_tray_icon("paused"),
            "busy": make_tray_icon("busy"),
        }
        self.tray = pystray.Icon(
            APP_NAME,
            icon=self._current_icon_image(),
            title=self._current_tooltip(),
            menu=self._build_menu(),
        )

        self.kb_listener: keyboard.Listener | None = None
        self.mouse_listener: mouse.Listener | None = None
        self.worker_thread = threading.Thread(target=self._worker_loop, daemon=True)

    # -- Config --

    def _load_config(self) -> dict:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        cfg = dict(DEFAULT_CONFIG)
        if CONFIG_PATH.exists():
            try:
                loaded = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    cfg.update(loaded)
            except Exception as exc:
                LOG.warning("Could not parse config.json, using defaults: %s", exc)
        else:
            self._save_config(cfg)
        return cfg

    def _save_config(self, cfg: dict | None = None) -> None:
        data = cfg if cfg is not None else self.config
        CONFIG_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")

    # -- Tray Helpers --

    def _current_icon_image(self) -> Image.Image:
        return self.icon_images["active" if self.config["live_autocorrect"] else "paused"]

    def _current_tooltip(self) -> str:
        state = "Active" if self.config["live_autocorrect"] else "Live Fix Paused"
        return f"{APP_NAME} ({state}) | Ctrl+Alt+G: Fix Grammar"

    def _refresh_tray(self, state: str | None = None) -> None:
        if state and state in self.icon_images:
            self.tray.icon = self.icon_images[state]
        else:
            self.tray.icon = self._current_icon_image()
        self.tray.title = self._current_tooltip()
        try:
            self.tray.update_menu()
        except Exception:
            pass

    def _notify(self, message: str, title: str = APP_NAME) -> None:
        if not self.config.get("notifications", True):
            return
        try:
            self.tray.notify(message, title)
        except Exception as exc:
            LOG.debug("Tray notification skipped: %s", exc)

    def _build_menu(self) -> pystray.Menu:
        def toggle_live(icon, item):
            self.config["live_autocorrect"] = not self.config["live_autocorrect"]
            self._save_config()
            self._reset_buffer()
            self._refresh_tray()

        def toggle_dev_pause(icon, item):
            self.config["pause_in_dev_apps"] = not self.config["pause_in_dev_apps"]
            self._save_config()
            self._refresh_tray()

        def toggle_notifications(icon, item):
            self.config["notifications"] = not self.config["notifications"]
            self._save_config()
            self._refresh_tray()

        def set_lang(lang_code: str):
            def _handler(icon, item):
                self.config["language"] = lang_code
                self._save_config()
                self._refresh_tray()
            return _handler

        def toggle_startup(icon, item):
            set_startup_enabled(not is_startup_enabled())
            self._refresh_tray()

        def show_hotkeys(icon, item):
            msg = (
                "TypeFix Shortcuts (Work Anywhere on Windows):\n\n"
                "• Live Spelling Auto-Correct: automatic when you press Space or punctuation\n"
                "• Ctrl + Alt + G : Fix spelling & grammar in selected text (or current line)\n"
                "• Ctrl + Alt + A : Select all & fix entire message / text box\n"
                "• Ctrl + Alt + Z : Undo last live fix & add word to your dictionary\n\n"
                "Tip: Live auto-correct automatically pauses in terminals & code editors,\n"
                "while hotkeys work everywhere."
            )
            ctypes.windll.user32.MessageBoxW(0, msg, f"{APP_NAME} — Hotkeys Guide", 0x40)

        def open_dictionary(icon, item):
            self.spell.load_user_words()
            subprocess.Popen(["notepad.exe", str(USER_WORDS_PATH)])

        def reload_dictionary(icon, item):
            self.spell.load_user_words()
            self._notify(f"Reloaded custom dictionary ({len(self.spell.user_words)} custom words).")

        def open_folder(icon, item):
            os.startfile(str(APP_DIR))

        def quit_app(icon, item):
            self.stop()

        lang_menu = pystray.Menu(
            pystray.MenuItem(
                "English (US)",
                set_lang("en-US"),
                checked=lambda item: self.config.get("language") == "en-US",
                radio=True,
            ),
            pystray.MenuItem(
                "English (UK)",
                set_lang("en-GB"),
                checked=lambda item: self.config.get("language") == "en-GB",
                radio=True,
            ),
            pystray.MenuItem(
                "Auto-Detect",
                set_lang("auto"),
                checked=lambda item: self.config.get("language") == "auto",
                radio=True,
            ),
        )

        return pystray.Menu(
            pystray.MenuItem(
                lambda item: f"TypeFix — {'Active' if self.config['live_autocorrect'] else 'Paused'}",
                None,
                enabled=False,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Live Spelling Auto-Correct",
                toggle_live,
                checked=lambda item: bool(self.config["live_autocorrect"]),
            ),
            pystray.MenuItem(
                "Pause Live Fix in Code Editors & Terminals",
                toggle_dev_pause,
                checked=lambda item: bool(self.config["pause_in_dev_apps"]),
            ),
            pystray.MenuItem(
                "Grammar Fix Notifications",
                toggle_notifications,
                checked=lambda item: bool(self.config["notifications"]),
            ),
            pystray.MenuItem("Grammar Language", lang_menu),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Hotkeys Guide...", show_hotkeys),
            pystray.MenuItem("Edit Custom Dictionary...", open_dictionary),
            pystray.MenuItem("Reload Custom Dictionary", reload_dictionary),
            pystray.MenuItem("Open TypeFix Folder", open_folder),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Start with Windows",
                toggle_startup,
                checked=lambda item: is_startup_enabled(),
            ),
            pystray.MenuItem("Quit TypeFix", quit_app),
        )

    # -- Input Listeners --

    def _reset_buffer(self, sentence_start: bool | None = None) -> None:
        with self._lock:
            self._word_buf.clear()
            self._word_dirty = False
            if sentence_start is not None:
                self._at_sentence_start = sentence_start

    def _win32_event_filter(self, msg, data) -> bool:
        # Ignore our own synthetic SendInput keystrokes completely!
        if getattr(data, "dwExtraInfo", 0) == MAGIC_EXTRA_INFO:
            return False
        return True

    def _on_mouse_click(self, x, y, button, pressed) -> None:
        if pressed:
            self._reset_buffer()

    def _is_modifier(self, key) -> str | None:
        if key in (keyboard.Key.ctrl, keyboard.Key.ctrl_l, keyboard.Key.ctrl_r):
            return "ctrl"
        if key in (keyboard.Key.alt, keyboard.Key.alt_l, keyboard.Key.alt_r, keyboard.Key.alt_gr):
            return "alt"
        if key in (keyboard.Key.cmd, keyboard.Key.cmd_l, keyboard.Key.cmd_r):
            return "win"
        if key in (keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r):
            return "shift"
        return None

    def _on_key_release(self, key) -> None:
        mod = self._is_modifier(key)
        if mod:
            self._modifiers_down.discard(mod)

    def _on_key_press(self, key) -> None:
        if self._injecting:
            return

        mod = self._is_modifier(key)
        if mod:
            self._modifiers_down.add(mod)
            return

        # Check Global Hotkeys: Ctrl + Alt + (G / A / Z)
        ctrl_held = "ctrl" in self._modifiers_down or bool(user32.GetAsyncKeyState(VK_CONTROL) & 0x8000)
        alt_held = "alt" in self._modifiers_down or bool(user32.GetAsyncKeyState(VK_MENU) & 0x8000)
        win_held = "win" in self._modifiers_down

        if ctrl_held and alt_held and not win_held:
            vk = getattr(key, "vk", None)
            ch = (getattr(key, "char", None) or "").lower()
            if vk == ord("G") or ch in ("g", "\x07"):
                self._reset_buffer()
                self._action_queue.put(("grammar_fix", "selection"))
                return
            if vk == ord("A") or ch in ("a", "\x01"):
                self._reset_buffer()
                self._action_queue.put(("grammar_fix", "all"))
                return
            if vk == ord("Z") or ch in ("z", "\x1a"):
                self._reset_buffer()
                self._action_queue.put(("undo_last", None))
                return

        # Any other Ctrl / Alt / Win shortcut resets word tracking
        if ctrl_held or alt_held or win_held:
            self._reset_buffer()
            return

        if not self.config.get("live_autocorrect", True):
            return

        # Detect window switch
        hwnd, proc_name = get_foreground_info()
        if hwnd != self._last_hwnd:
            self._last_hwnd = hwnd
            self._reset_buffer(sentence_start=True)

        # Handle special keys
        if key == keyboard.Key.backspace:
            with self._lock:
                if self._word_buf:
                    self._word_buf.pop()
                else:
                    self._word_dirty = True
            return

        if key == keyboard.Key.space:
            self._handle_word_boundary(" ", hwnd, proc_name)
            return

        if key == keyboard.Key.enter:
            # Never auto-backspace across Enter (Enter sends messages in chat apps!)
            self._reset_buffer(sentence_start=True)
            return

        if key in (
            keyboard.Key.tab,
            keyboard.Key.esc,
            keyboard.Key.delete,
            keyboard.Key.left,
            keyboard.Key.right,
            keyboard.Key.up,
            keyboard.Key.down,
            keyboard.Key.home,
            keyboard.Key.end,
            keyboard.Key.page_up,
            keyboard.Key.page_down,
        ):
            self._reset_buffer()
            return

        char = getattr(key, "char", None)
        if not char:
            return

        if char in BOUNDARY_CHARS:
            self._handle_word_boundary(char, hwnd, proc_name)
            return

        if char.isalpha() or char == "'":
            with self._lock:
                if len(self._word_buf) < 40:
                    self._word_buf.append(char)
                else:
                    self._word_dirty = True
            return

        # Any other character (digits, /, \, @, _, -, (, etc.) marks token dirty
        with self._lock:
            self._word_buf.clear()
            self._word_dirty = True

    def _handle_word_boundary(self, trigger_char: str, hwnd: int, proc_name: str) -> None:
        with self._lock:
            word = "".join(self._word_buf)
            dirty = self._word_dirty
            at_start = self._at_sentence_start
            self._word_buf.clear()
            self._word_dirty = False
            if trigger_char in (".", "!", "?"):
                self._at_sentence_start = True
            elif word:
                self._at_sentence_start = False

        if dirty or not word:
            return

        # Skip live autocorrect in excluded dev/terminal apps if enabled
        if self.config.get("pause_in_dev_apps", True):
            excluded = {a.lower() for a in self.config.get("excluded_apps", DEFAULT_EXCLUDED_APPS)}
            if proc_name in excluded:
                return

        suggestion = self.spell.suggest_live(word, at_sentence_start=at_start)
        if suggestion and suggestion != word:
            self._action_queue.put(("live_replace", (word, suggestion, trigger_char, hwnd)))

    # -- Background Worker --

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                action, payload = self._action_queue.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                if action == "live_replace":
                    self._do_live_replace(*payload)  # type: ignore[misc]
                elif action == "grammar_fix":
                    self._do_grammar_fix(str(payload))
                elif action == "undo_last":
                    self._do_undo_last()
            except Exception as exc:
                LOG.exception("Error in worker action %s: %s", action, exc)

    def _do_live_replace(self, original: str, corrected: str, trigger: str, expected_hwnd: int) -> None:
        # Ensure user didn't switch windows in the last few milliseconds
        current_hwnd, _ = get_foreground_info()
        if expected_hwnd and current_hwnd != expected_hwnd:
            return
        self._injecting = True
        try:
            time.sleep(0.01)  # Let trigger char settle in target app
            Win32Input.send_backspaces_and_text(len(original) + len(trigger), corrected + trigger)
            self._last_correction = (original, corrected, trigger, time.monotonic(), current_hwnd)
            LOG.info("Live fix: '%s' -> '%s'", original, corrected)
        finally:
            time.sleep(0.02)
            self._injecting = False

    def _do_undo_last(self) -> None:
        if not self._last_correction:
            self._notify("No recent auto-correction to undo.")
            return
        original, corrected, trigger, ts, expected_hwnd = self._last_correction
        if time.monotonic() - ts > 60:
            self._notify("Last auto-correction is too old to undo.")
            return

        Win32Input.wait_modifiers_released()
        current_hwnd, _ = get_foreground_info()
        self.spell.add_user_word(original)

        if current_hwnd == expected_hwnd:
            self._injecting = True
            try:
                Win32Input.send_backspaces_and_text(len(corrected) + len(trigger), original + trigger)
            finally:
                time.sleep(0.02)
                self._injecting = False

        self._last_correction = None
        LOG.info("Reverted '%s' -> '%s' and added to dictionary.", corrected, original)
        self._notify(f'Reverted to "{original}" and added it to your custom dictionary.')

    def _safe_clipboard_get(self) -> tuple[bool, str]:
        try:
            return True, pyperclip.paste()
        except Exception:
            return False, ""

    def _capture_selection_or_line(self, mode: str) -> tuple[str, bool, bool, str]:
        """
        Capture text via clipboard.
        Returns (captured_text, auto_selected_line, had_orig_clip, orig_clip).
        """
        had_orig, orig_clip = self._safe_clipboard_get()
        sentinel = f"__TYPEFIX_{uuid.uuid4().hex}__"
        try:
            pyperclip.copy(sentinel)
        except Exception:
            return "", False, had_orig, orig_clip

        def wait_copy(timeout: float = 0.25) -> str:
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                time.sleep(0.02)
                ok, val = self._safe_clipboard_get()
                if ok and val != sentinel:
                    return val
            return ""

        auto_selected = False
        if mode == "all":
            Win32Input.send_combo(VK_CONTROL, VK_A)
            time.sleep(0.05)
            Win32Input.send_combo(VK_CONTROL, VK_C)
            captured = wait_copy(0.30)
            auto_selected = True
        else:
            Win32Input.send_combo(VK_CONTROL, VK_C)
            captured = wait_copy(0.22)
            if not captured:
                # Nothing selected -> select from cursor to start of current line
                Win32Input.send_combo(VK_SHIFT, VK_HOME)
                time.sleep(0.04)
                Win32Input.send_combo(VK_CONTROL, VK_C)
                captured = wait_copy(0.25)
                auto_selected = True

        return captured, auto_selected, had_orig, orig_clip

    def _do_grammar_fix(self, mode: str) -> None:
        self._refresh_tray("busy")
        self._injecting = True
        had_orig = False
        orig_clip = ""
        try:
            Win32Input.wait_modifiers_released()
            captured, auto_selected, had_orig, orig_clip = self._capture_selection_or_line(mode)

            if not captured or not captured.strip():
                self._notify("No text selected or found on this line.")
                return

            lang = self.config.get("language", "en-US")
            fixed, count, source = self.grammar.fix_text(captured, language=lang)

            if count > 0 and fixed != captured:
                pyperclip.copy(fixed)
                time.sleep(0.03)
                Win32Input.send_combo(VK_CONTROL, VK_V)
                time.sleep(0.18)  # Let target app finish reading clipboard before restoring
                suffix = " (offline)" if source == "offline" else ""
                noun = "issue" if count == 1 else "issues"
                LOG.info("Grammar fix (%s): %d %s fixed.", source, count, noun)
                self._notify(f"Fixed {count} {noun}{suffix}.")
            else:
                if auto_selected:
                    # Deselect and return cursor to end of line/text
                    Win32Input.send_key(VK_RIGHT)
                suffix = " (offline)" if source == "offline" else ""
                self._notify(f"Looks great — no issues found{suffix}.")
        finally:
            if had_orig and orig_clip:
                try:
                    pyperclip.copy(orig_clip)
                except Exception:
                    pass
            time.sleep(0.03)
            self._injecting = False
            self._refresh_tray()

    # -- Lifecycle --

    def start(self) -> None:
        LOG.info("Starting %s (Python %s)...", APP_NAME, sys.version.split()[0])
        self.worker_thread.start()
        self.kb_listener = keyboard.Listener(
            on_press=self._on_key_press,
            on_release=self._on_key_release,
            win32_event_filter=self._win32_event_filter,
        )
        self.mouse_listener = mouse.Listener(on_click=self._on_mouse_click)
        self.kb_listener.start()
        self.mouse_listener.start()

        def on_ready(icon):
            icon.visible = True
            self._notify(
                "Running in your system tray! Live spelling fix is ON. Press Ctrl+Alt+G anywhere to fix grammar."
            )

        self.tray.run(setup=on_ready)

    def stop(self) -> None:
        LOG.info("Stopping %s...", APP_NAME)
        self._stop_event.set()
        if self.kb_listener:
            self.kb_listener.stop()
        if self.mouse_listener:
            self.mouse_listener.stop()
        self.tray.stop()


def main() -> None:
    mutex = acquire_single_instance_mutex()
    if not mutex:
        LOG.info("%s is already running; exiting duplicate instance.", APP_NAME)
        return
    try:
        app = TypeFixApp()
        app.start()
    finally:
        kernel32.CloseHandle(mutex)


if __name__ == "__main__":
    main()
