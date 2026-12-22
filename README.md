# TypeFix — System-Wide Spelling Auto-Correct & Grammar Fixer for Windows

A lightweight, native-feeling Windows system tray utility that automatically corrects spelling mistakes as you type **anywhere on your PC** and fixes full-sentence grammar on demand with a single keyboard shortcut.

![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?logo=windows&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)

---

## Features

- **Instant Live Spelling Auto-Correct (Offline, <1ms)**
  - Works across browsers, WhatsApp Desktop, Discord, Notepad, Word, chat apps, and more.
  - Powered by [SymSpell](https://github.com/mammothb/symspellpy) (82,765-word English frequency dictionary) plus a curated common-typo & contraction map (`dont` → `don't`, `gramatical` → `grammatical`, `becuase` → `because`).
  - Smart safeguards: ignores ALL-CAPS acronyms, CamelCase identifiers, URLs/paths, mid-sentence proper nouns, and automatically pauses in terminals & code editors (toggleable from the tray).
- **One-Shortcut Full Grammar & Spelling Fixer**
  - Powered by the free public [LanguageTool API](https://languagetool.org/) (no account or API key needed), with an automatic offline spellcheck fallback if you're disconnected.
  - Preserves your clipboard contents and leading/trailing whitespace.
- **Self-Learning Custom Dictionary**
  - Made a correction you didn't want? Press **`Ctrl + Alt + Z`** to revert it immediately and permanently add the word to `user_words.txt`.
- **Clean Windows System Tray App**
  - Runs silently in the background (`pythonw.exe`, zero console windows).
  - Toggle live auto-correct, switch language (`en-US`, `en-GB`, `auto`), edit your custom dictionary, or toggle **Start with Windows** directly from the tray menu.

---

## Global Keyboard Shortcuts

| Shortcut | Action |
| --- | --- |
| *(Automatic on `Space` / punctuation)* | Live offline spelling auto-correct |
| **`Ctrl + Alt + G`** | Fix spelling & grammar in **selected text** (or the **current line** if nothing is selected) |
| **`Ctrl + Alt + A`** | Select all & fix spelling & grammar in the entire active text box / message |
| **`Ctrl + Alt + Z`** | Undo the last live auto-correction and add the original word to your custom dictionary |

---

## Quick Installation (Windows)

### Option 1: One-Click Installer (Recommended)
1. Ensure **Python 3.10+** is installed on Windows.
2. Clone or download this repository.
3. Double-click **`install.bat`**.

This automatically creates an isolated virtual environment in `%LOCALAPPDATA%\TypeFix`, installs dependencies, adds **TypeFix** to your Start Menu and Windows Startup, and launches it into your system tray.

### Option 2: Run Manually from Source
```powershell
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
python typefix.py
```

### Uninstall
Double-click **`uninstall.bat`** to stop TypeFix and cleanly remove its shortcuts and `%LOCALAPPDATA%\TypeFix` directory.

---

## How It Works

1. **Global Input Hook (`pynput`)** tracks word boundaries and global hotkeys while tagging synthetic Win32 events (`MAGIC_EXTRA_INFO`) so TypeFix never loops on its own keystrokes.
2. **Win32 `SendInput` (`ctypes`)** delivers fast Unicode replacements and clipboard shortcuts (`Ctrl+C`, `Shift+Home`, `Ctrl+V`) with proper `KEYEVENTF_EXTENDEDKEY` flags and modifier-release waits.
3. **Foreground Process Detection (`QueryFullProcessImageNameW`)** pauses live spelling replacements inside developer terminals and IDEs while keeping manual grammar hotkeys available everywhere.

---

## Configuration

Settings and personal data live in `%LOCALAPPDATA%\TypeFix\`:
- `config.json` — Toggle live auto-correct, notifications, language, and excluded apps.
- `user_words.txt` — Add one custom word per line (names, slang, domain terms) to never auto-correct.
- `typefix.log` — Rotating diagnostic log.

---

## Author

Built by **Muhammad Bilal** — BS Computer Science, NUST Balochistan Campus, Quetta.  
Licensed under the [MIT License](LICENSE).
