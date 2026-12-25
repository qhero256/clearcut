<div align="center">

### 🇬🇧 English &nbsp;·&nbsp; [🇪🇸 Español](README.es.md)

<img src="AutoSuite/assets/icon.png" width="110" alt="ClearCut logo">

# ClearCut

### Edit your videos, clean your voice and cut the silences. One app, for free.

Video editor · Voice cleaning · Silence remover · Subtitles · Music that fits · Vertical videos

Made by **Qhero** · [qhero.net](https://qhero.net) · [License and credits](#-privacy-license-and-credits)

[![Download](https://img.shields.io/github/v/release/qhero256/clearcut?label=download&color=2bd4d9)](https://github.com/qhero256/clearcut/releases/latest)
[![Tests](https://github.com/qhero256/clearcut/actions/workflows/pruebas.yml/badge.svg?branch=main)](https://github.com/qhero256/clearcut/actions/workflows/pruebas.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-2ed573.svg)](LICENSE)
![Windows · macOS · Linux](https://img.shields.io/badge/Windows%20·%20macOS%20·%20Linux-f5a524.svg)

**[⚡ Install it](#-install-clearcut) · [🎬 Your first video](#-your-first-video) · [🧹 Remove it](#-remove-it-as-if-it-had-never-been-there) · [💛 Support](https://qhero.net/donaciones/)**

<img src="docs/img/editor-en.jpg" width="900" alt="The ClearCut editor: library, preview, properties and timeline">

</div>

---

## 🤔 What is ClearCut?

A video editor for people who want to **publish**, not to study a manual:

1. Drop your clips into the window.
2. Press one button to remove the silences and another to clean the voice.
3. Add a title and a song, and export.

Everything happens **on your computer**: no account, no watermark, no time limit, and nothing is uploaded. If you *choose* to
[connect an AI](#-edit-with-the-ai-you-already-use), it gets a written description of the project, never the video itself.

🌍 In 14 languages: English, Spanish, Portuguese, French, Italian, Indonesian, Filipino, Turkish, Greek, Japanese, Chinese, Hindi, Arabic and Persian. It opens in your computer's language; the 🌐 button at the bottom changes it.

## ⚡ Install ClearCut

It takes a few minutes and works the same way on the three systems: it goes into **your user folder**, asks for no
administrator password and does not touch the Python you may already have.

### Option 1: one command

<table>
<tr><th>🪟 Windows</th><td>

Right-click the **Start** button › **Terminal** (or **Windows PowerShell**), paste this and press <kbd>Enter</kbd>:

```powershell
irm https://raw.githubusercontent.com/qhero256/clearcut/main/install.ps1 | iex
```

</td></tr>
<tr><th>🍎 macOS</th><td>

Open **Terminal** (<kbd>Cmd</kbd>+<kbd>Space</kbd>, type *Terminal*), paste this and press <kbd>Enter</kbd>:

```bash
curl -fsSL https://raw.githubusercontent.com/qhero256/clearcut/main/install.sh | sh
```

</td></tr>
<tr><th>🐧 Linux</th><td>

Open a terminal (<kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>T</kbd>), paste this with <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>V</kbd>
and press <kbd>Enter</kbd>:

```bash
curl -fsSL https://raw.githubusercontent.com/qhero256/clearcut/main/install.sh | sh
```

</td></tr>
</table>

ClearCut opens by itself when it finishes, and stays in your applications menu. 🎉
**To update it**, run the same line again: your settings and projects are kept.

> [!TIP]
> Like to read a script before running it? Here they are: [install.sh](install.sh) · [install.ps1](install.ps1). They download
> this version over HTTPS and check its SHA-256 sum before using it.

### Option 2: download it

1. **[⬇ Download ClearCut 5.1.1 (ZIP)](https://github.com/qhero256/clearcut/releases/download/v5.1.1/ClearCut-5.1.1.zip)** and unzip it wherever you want to keep it.
2. Open the file for your system:

| System | Open | If it complains the first time |
|---|---|---|
| 🪟 **Windows** | `ClearCut.bat` | «Windows protected your PC»: **More info › Run anyway** |
| 🍎 **macOS** | `ClearCut.command` | System Settings › Privacy & Security › **Open Anyway** |
| 🐧 **Linux** | `ClearCut.sh` | If it opens as text: right-click › **Run as a program**, or `bash ClearCut.sh` in a terminal |

> [!NOTE]
> Those warnings appear because ClearCut is not signed with a paid certificate. With the command of option 1 they do not appear.

<details><summary><b>What does my computer need?</b></summary>

| | Minimum | Comfortable |
|---|---|---|
| System | Windows 10 or 11 (64-bit), macOS 14 or later, Linux from 2022 on (Ubuntu 22.04, Mint 21, Debian 12, Fedora 35…) | |
| Processor | 2 cores | 4 cores or more |
| Memory | 4 GB | 8 GB (16 GB for the AI modules) |
| Disk | 1.5 GB | plus your videos, and up to 5 GB if you install every AI module |

Internet is needed the first time only (about 300 MB) and to download AI modules. On a modest computer choose **Light** in
Settings: the preview loses sharpness, but the final video comes out just as good.

</details>

## 🎬 Your first video

1. **New video**, and drag your clips into the window. They line up one after another.
2. Select a clip and press **Assistants › Remove silences**, then **Clean up the voice**.
3. Add a title from **Text** and a song from **Audio**. **Lower music under speech** does the mixing.
4. **Export** (<kbd>Ctrl</kbd>+<kbd>E</kbd>).

## ✨ What it does

| | |
|---|---|
| ✂️ **Edit** | As many tracks as you need, snapping, split, trim, speed, reverse, markers and undo. Record your voice while you watch the video |
| 🎞️ **Animate** | 44 transitions, 24 in/out animations, 11 loops, and keyframes for position, size, rotation, opacity and volume |
| 🎨 **Decorate** | 21 color filters, 13 effects, green screen, blend modes, crop and blurred background |
| 🔤 **Explain** | 19 text styles, arrows, speech bubbles, blur or pixelate an area, spotlight, magnifier and 12 sound effects |
| 💬 **Subtitle** | Type them, or open an `.srt` or `.vtt` file. They are saved as `.srt` too when you export |
| 🪄 **Assistants** | One click on a clip: remove silences · clean up the voice · lower music under speech · fit the music to the video · vertical version · freeze this moment |
| 📤 **Export** | MP4 (H.264, HEVC, AV1), WebM, MOV ProRes, GIF, MP3 or WAV |

### 🧰 Quick tools, without opening the editor

<img src="docs/img/herramientas-en.jpg" width="900" alt="The Tools page: clean and cut, subtitles, split tracks, music length, looping video, resolution and photo size">

### 💬 Edit with the AI you already use

Connect **ChatGPT, Claude, Gemini, Perplexity, Kimi, Qwen, DeepSeek, Grok, Mistral** or any other of the 20 on the list, and ask in
your own words: *«cut what I repeat, add a title at the start and zoom in on the important part»*.

<img src="docs/img/ia-en.jpg" width="560" alt="Edit with AI: a request in plain words and the list of changes it proposes, each with its checkbox">

- **You decide.** You see the list of changes before anything happens, untick what you do not like, and one <kbd>Ctrl</kbd>+<kbd>Z</kbd>
  undoes them all.
- **You know what is sent:** names, times, settings and texts of the project. A few small images too, only if you switch that on.
  Never the video or the sound.
- **Your key stays yours:** it is kept in your system's own keychain and only travels to the service you chose.
- **No key?** Copy the request, paste it in the web page of any AI and bring back its answer. Or use **Ollama** or **LM Studio**, which run on
  your own computer, free and offline.

It is in **Assistants › Edit with AI**. The key is created on the website of each AI, and what you use is charged by that company
(some give a free part). A chat subscription, such as ChatGPT Plus, usually does not include it.

### 🧠 AI modules, only if you want them

For computers that can handle them: automatic subtitles, background removal without a green screen, voice and music separation,
and better resolution. Each one is downloaded only when you ask for it, works without internet afterwards and uses your graphics
card if it can. They come switched off.

<details><summary><b>⌨️ Keyboard shortcuts</b></summary>

| Action | Key |
|---|---|
| Play or pause | Space |
| Split at the cursor | S |
| Remove what is left / right of the cursor | Q / W |
| Delete | Del |
| Undo · Redo | Ctrl+Z · Ctrl+Y |
| Copy · Cut · Paste · Duplicate | Ctrl+C · Ctrl+X · Ctrl+V · Ctrl+D |
| One frame / one second | ← → / Shift+← → |
| Previous · next cut | ↑ · ↓ |
| Marker · See the whole project | M · 0 |
| Save · Export · Help | Ctrl+S · Ctrl+E · F1 |

On a Mac, use <kbd>Cmd</kbd> instead of Ctrl.

</details>

## 🧹 Remove it, as if it had never been there

**From the app:** Settings › **Uninstall ClearCut…**

**Or with one command**, even if the app no longer opens:

| System | Command |
|---|---|
| 🪟 **Windows** | `irm https://raw.githubusercontent.com/qhero256/clearcut/main/uninstall.ps1 \| iex` |
| 🍎 **macOS** and 🐧 **Linux** | `curl -fsSL https://raw.githubusercontent.com/qhero256/clearcut/main/uninstall.sh \| sh` |

It removes the program, its own Python, the AI modules, the settings, the temporary files and the menu shortcut. **Your videos and
projects are never touched**, and if you had one unsaved, it is left in your user folder. If you downloaded the ZIP, delete that
folder too.

## 🆘 If something goes wrong

| What happens | What to do |
|---|---|
| «Could not download» while installing | Check the connection and run it again: it continues where it left off |
| It does not open on Linux | Open a terminal in its folder and run `bash ClearCut.sh`: it says what is missing |
| The preview stutters | Settings › **Light**. The exported video is not affected |
| The first words after a pause get cut | In **Remove silences**, raise the air left around each cut |
| A clip says «Not found» | The file was moved or renamed: right-click it in the library and replace it |
| It closed suddenly | Open it again: it offers to recover the project (it saves itself every few seconds) |

Something else? Press **Report a problem** at the bottom of the window, or [write to us here](https://qhero.net/contactanos/). For a security problem, see [SECURITY.md](SECURITY.md).

> [!NOTE]
> Every version is installed, opened, tested and removed automatically on Windows, macOS and Linux before it is published. Daily
> use by a real person has only been on Linux so far: if something looks odd on Windows or macOS, please tell us.

## 🔒 Privacy, license and credits

- **Privacy:** no accounts, no statistics, no telemetry. It only goes online to download what you ask for and, if you
  connect an AI, to talk to that service when you press the button.
- **License:** [MIT](LICENSE) © 2026 [Qhero](https://qhero.net). You can use it for paid work; what you make with it is yours.
- **Built with** Qt, FFmpeg, PyAV, DeepFilterNet and other free projects: the full list, with their licenses, is in
  [TERCEROS.md](TERCEROS.md).
- Provided «as is», without warranty. Use only material you have the rights to. Windows, macOS, YouTube and the other names belong
  to their owners, who have no relation to ClearCut.

<div align="center">

### 💛 Does ClearCut save you time? [You can support it here](https://qhero.net/donaciones/)

<sub>**For developers** (in Spanish): [Map](docs/MAP.md) · [Architecture](docs/ARCHITECTURE.md) · [Rules](docs/REGLAS.md) ·
[Changelog](docs/CHANGELOG.md) · [Security](docs/SEGURIDAD.md) · tests: `bash scripts/probar.sh`</sub>

</div>
