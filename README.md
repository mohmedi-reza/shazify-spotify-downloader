<div align="center">

<img src="./readmeAssets/social-preview.png" alt="Shazify" width="860" />

# Shazify

**Download Spotify playlists, albums, and tracks to local files — with cover art and tags.**

macOS · Windows · Linux &nbsp;·&nbsp; free & open source &nbsp;·&nbsp; GUI + CLI

<p>
  <a href="https://github.com/mohmedi-reza/shazify-spotify-downloader/releases/latest"><img alt="Download" src="https://img.shields.io/github/v/release/mohmedi-reza/shazify-spotify-downloader?style=flat-square&label=download&color=f5f5f7&labelColor=0a0a0a"></a>
  <a href="https://github.com/mohmedi-reza/shazify-spotify-downloader/releases"><img alt="Downloads" src="https://img.shields.io/github/downloads/mohmedi-reza/shazify-spotify-downloader/total?style=flat-square&label=downloads&color=a1a1a6&labelColor=0a0a0a"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/badge/license-Custom-7c7c80?style=flat-square&labelColor=0a0a0a"></a>
</p>

<img src="./readmeAssets/app-window.png" alt="Shazify glass desktop UI" width="860" />

</div>

> Educational project. Use only for content you own or are allowed to download. See [DISCLAIMER.md](DISCLAIMER.md).

## Download

| Platform | Asset |
| --- | --- |
| **macOS (Apple Silicon)** | [`Shazify-macOS.pkg`](https://github.com/mohmedi-reza/shazify-spotify-downloader/releases/latest) — double-click to install |
| **macOS (Intel)** | [`Shazify-macOS-Intel.pkg`](https://github.com/mohmedi-reza/shazify-spotify-downloader/releases/latest) |
| **Windows** | [`Shazify-Setup.exe`](https://github.com/mohmedi-reza/shazify-spotify-downloader/releases/latest) — installer |
| **Linux** | [`Shazify-Linux`](https://github.com/mohmedi-reza/shazify-spotify-downloader/releases/latest) (portable binary) |

FFmpeg is bundled. macOS installs into Applications; Windows into Program Files.

**Homebrew (macOS)**

```bash
brew tap mohmedi-reza/shazify https://github.com/mohmedi-reza/shazify-spotify-downloader
brew install --cask mohmedi-reza/shazify/shazify
```

**CLI one-liners** — [docs/CLI.md](docs/CLI.md)

```bash
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/mohmedi-reza/shazify-spotify-downloader/main/scripts/install.sh | sh
```

```powershell
# Windows
iwr -useb https://raw.githubusercontent.com/mohmedi-reza/shazify-spotify-downloader/main/scripts/install.ps1 | iex
```

## What you get

- Paste a Spotify track, album, or playlist link — MP3 / M4A / FLAC / Opus / WAV with tags & cover
- Auto-download what’s playing in Spotify (macOS Automation · Windows SMTC)
- Local library: Downloads, custom folders, playlists, Liked Songs
- Global hotkeys · resume last track · lean release builds (no Chromium bloat)

## Quick start (from source)

Python **3.11+**.

```bash
git clone https://github.com/mohmedi-reza/shazify-spotify-downloader.git
cd shazify-spotify-downloader
pip install -r req.txt
python Spotify_Downloader.py --show
```

```bash
pip install pyinstaller && pyinstaller Shazify.spec   # → dist/
```

## Verify a release

```bash
sha256sum -c checksums.txt --ignore-missing
gh attestation verify Shazify-Setup.exe --repo mohmedi-reza/shazify-spotify-downloader
```

Details: [SECURITY.md](SECURITY.md).

## How it works

Metadata from Spotify’s public pages → matching audio via [yt-dlp](https://github.com/yt-dlp/yt-dlp) → FFmpeg + [Mutagen](https://mutagen.readthedocs.io/) for format, tags, and art. Optional lyrics via [LRCLIB](https://lrclib.net) (off by default).

## Support

Issues & PRs welcome — [CONTRIBUTING.md](CONTRIBUTING.md). Security: [SECURITY.md](SECURITY.md).

Made by **Reza Mohmedi**.
