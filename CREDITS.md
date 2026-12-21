# Credits and licences

## bbc-mods

The files in `modfiles\` and the TV-mod changes come from **bbc-mods**:

- Project: <https://github.com/fxceless/bbc-mods>
- Base commit for the TV mod source patch: `772501c` (Custom Radio v0.7.8 line)
- Licence: GNU General Public License, version 3 or later. Full text: `LICENSE-GPL-3.0.txt` and `extras\bbc-mods\LICENSE-bbc-mods.txt`.

| File | What it is |
| --- | --- |
| `modfiles\xinput1_4.dll` | Universal loader proxy. For Vodka it goes in the game root; for Larp it goes in `bin\`. |
| `modfiles\bbc_mods.dll` | Mod loader. For Vodka it goes in the game root; for Larp it goes in `bin\`. |
| `modfiles\mods\custom_radio.dll` | Custom Radio with the TV changes (`TV-App.txt`, TV arcade frames, launch tile, dynamic-resolution live picture up to 3840x2160 refreshed up to 30 times per second, keyboard Arcade hotkey, game pause after a 5-second settle time while the arcade or emulator is open on the TV page, live low-VRAM and CPU Vodka settings lowered while the Arcade is open (render scale, ray-traced shadows, streamed texture budgets, crowd/traffic, draw distance, texture detail) and restored on exit, and idle when the TV page is closed). Built from the patched source below. |

SHA-256 of the included mod files:

- `xinput1_4.dll`: `a0516f35ec2e46b47f426ed64b92d1a44300ce9da80cfb8ceafe3c803e7b6a1c`
- `bbc_mods.dll`: `4b326cb8d7d2e894f6126b8e2a67e0f8e94a252dacba2b4ad6e0b8d87a316c02`
- `custom_radio.dll`: `91326e5fd19721f43257749adffa3ad711ce6b28680e00cb8a2773dfbc536c66`

The TV changes are in `extras\bbc-mods\bbc-mods-tv-mod.patch`. It applies to bbc-mods commit `772501c`. It adds `mods/custom-radio/src/pad.rs` and `mods/custom-radio/src/tv.rs`, small changes in `icons.rs`, `lib.rs`, and `radio.rs`, and loader changes in `loader/src/lib.rs` (reuse a mod DLL that is already loaded by file name, and catch the title image by DLL notification when another mod replaces the loader import). The same patch builds both `custom_radio.dll` and `xinput1_4.dll`.

1. Check out bbc-mods commit `772501c`.
2. Apply `extras\bbc-mods\bbc-mods-tv-mod.patch` to the bbc-mods repository root.
3. Run `cargo build --release --manifest-path mods/custom-radio/Cargo.toml`.
4. Use `mods/custom-radio/target/release/custom_radio.dll` as `mods\custom_radio.dll`.

Source for this build: the bbc-mods project at <https://github.com/fxceless/bbc-mods>, plus the included patch. If you need the changed sources another way, open an issue on this project.

The arcade and TV frame protocol are designed for the TV mod interface described above.

## PCSX2

- Project: <https://pcsx2.net/> / <https://github.com/PCSX2/pcsx2>
- Licence: GNU GPL v3 or later (PCSX2 source headers use `GPL-3.0+`).
- Installed version: official PCSX2 v2.8.2 Windows x64 Qt build, downloaded from the PCSX2 GitHub release.
  - URL: `https://github.com/PCSX2/pcsx2/releases/download/v2.8.2/pcsx2-v2.8.2-windows-x64-Qt.7z`
  - SHA-256: `7dfc829ca1994cc1045ac49f05e39b6cf968b72e6a374c40e05c2a2b4ac200b4`

The optional PS2TV patch is included in `extras\ps2tv\pcsx2-tv-picture.patch`. It adds the shared-memory/file TV picture output and hides the emulator windows in `-nogui` mode. It applies on top of PCSX2 tag `v2.8.2`. This patch is distributed under GPL-3.0-or-later, matching PCSX2. The release includes `Jasons-Arcade-Patch-PS2TV.zip` beside the main release ZIP, which contains the patched PS2TV build and its source patch; Setup downloads the official PCSX2 archive and applies the patch when PS2 is selected. Setup downloads the patch ZIP from the `emulatorpatches.ps2` entry in `sources.json` when `url` and `sha256` are set, or uses a copy beside `Install.ps1`.

## Project64

- Project: <https://www.pj64-emu.com/>
- Installed version: Project64 3.0.1 (Zip), downloaded from the official Project64 download page.
  - URL: `https://www.pj64-emu.com/file/project64-3-0-1-5664-2df3434/`
  - SHA-256: `f8be471f105e844e32589d21f3c1ee466d5ff4d93b8b7aff69e1badf511faf7f`

The portable settings templates in `config\` are based on the working Project64 configuration (N-Rage XInput and GLideN64). Project64 and its bundled plugins keep their own licences; no Project64 files are included in this repository.

### GLideN64 TV plugin patch

- Project: <https://github.com/gonetz/GLideN64>
- Licence: GNU General Public License version 2 (see `LICENSE` in the GLideN64 source).
- Base commit: `c36ffa97f7f6780de395cdfe1ce6735cf590b204` (`c36ffa9`), the revision bundled with Project64 3.0.1.5664-2df3434.

The optional patch `extras\project64-tv\gliden64-tv.patch` adds the shared-memory/file TV picture output to GLideN64's Windows OpenGL display window. It is distributed under GPL-2.0, matching GLideN64. The patch applies to the GLideN64 source at that commit and builds the 32-bit Zilmar plugin (`GLideN64.dll`). See `extras\project64-tv\README.md` for build steps. The release includes `Jasons-Arcade-Patch-Project64.zip` beside the main release ZIP, which contains the patched `GLideN64.dll` and its source patch. Setup applies it when Nintendo 64 is selected.

## Xemu

- Project: <https://xemu.app/> / <https://github.com/xemu-project/xemu>
- Licence: GNU GPL v2 (see the `LICENSE.txt` included in the downloaded archive).
- Installed version: Xemu v0.8.141 Windows x86_64, downloaded from the official Xemu GitHub release.
  - URL: `https://github.com/xemu-project/xemu/releases/download/v0.8.141/xemu-0.8.141-windows-x86_64.zip`
  - SHA-256: `41e17e305b5b3e80d3a6d4336000077b362a2e38689684fd682a87090682a1c5`

The release includes `Jasons-Arcade-Patch-Xemu.zip` beside the main release ZIP, which contains the patched `xemu.exe`, its runtime DLLs, and its source patch; Setup downloads the official Xemu release and applies the patch when Xbox is selected. The Arcade opens Xbox in true fullscreen by default. Press F11 to show it on the in-game TV picture instead, or set `"start_fullscreen": false` in the Xbox entry of `PS2VI\Arcade\emulators.json`.

## Dolphin

- Project: <https://dolphin-emu.org/> / <https://github.com/dolphin-emu/dolphin>
- Licence: GNU GPL v2 or later (see the Dolphin licences in its distribution).
- Installed version: Dolphin 2609b x64, downloaded from the official Dolphin release.
  - URL: `https://dl.dolphin-emu.org/releases/2609b/dolphin-2609b-x64.7z`
  - SHA-256: `926eb7594d885b4fba8fd9807058d90618efab4b3d75d1ef297022ba14925133`

The optional Dolphin TV patch is included in `extras\dolphin-tv\dolphin-tv-picture.patch`. It renders the finished post-processed picture into 2560x1440 shared-memory frames with the same shadow-only contrast curve as the other TV builds. The release includes `Jasons-Arcade-Patch-Dolphin.zip` beside the main release ZIP, which contains the patched `Dolphin.exe` and its source patch; Setup downloads the official Dolphin release and applies the patch when GameCube / Wii is selected.

## ViceTube (yt-dlp and FFmpeg)

- **yt-dlp** — <https://github.com/yt-dlp/yt-dlp> — licence: Unlicense (public domain). Setup downloads `yt-dlp.exe` release 2026.12.12 into `PS2VI\Arcade\bin\`.
  - URL: `https://github.com/yt-dlp/yt-dlp/releases/download/2026.12.12/yt-dlp.exe`
  - SHA-256: `4ecf269cf8d492df9a1e5c8b52658a2b531bb18cb7739045229707fa3d8c76b6`
- **FFmpeg** — <https://ffmpeg.org/> — version 9.0.2 essentials build by Gyan (<https://www.gyan.dev/ffmpeg/builds/>), obtained from the `imageio-ffmpeg` 0.8.2 wheel (<https://github.com/imageio/imageio-ffmpeg>, BSD-2-Clause wrapper; FFmpeg build keeps its own licence). Setup downloads it into `PS2VI\Arcade\bin\ffmpeg.exe`.
  - Wheel URL: `https://files.pythonhosted.org/packages/d9/07/73b19acba7237928a8199c5526d9370b842bf51db457c4cbe835d7d2b9cd/imageio_ffmpeg-0.8.2-py3-none-win_amd64.whl`
  - Wheel SHA-256: `c5d528e1daa9c17c71d7a600c31e1a0983ca739a20dd014159b2b7431b0b1ea7`
  - `ffmpeg.exe` SHA-256: `3256173f3f8bffd7df12227c68adf68025edb1832273a9530688a7bb1ed8edec`

The ViceTube player (`arcade\youtube_app.py`) uses these tools to search, resolve streams, and decode them directly into the TV shared memory `Local\PS2VI-TV`; sound goes through Windows waveOut. No account is needed. The project ships no video content.

## Python

The optional portable runtime is Python 3.12.10 embeddable amd64 from <https://www.python.org/>:

- URL: `https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip`
- SHA-256: `4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3`

The arcade uses these PyPI packages, installed into the portable runtime if needed:

- NumPy 2.2.6 (BSD-3-Clause)
- Pillow 12.3.0 (MIT-CMU)
- opencv-python 5.1.0.95 (Apache-2.0)
- windows-capture 2.0.1 (MIT)

## Project scripts and assets

The scripts, config templates, arcade code, and arcade media in this repository are provided to set up and run Jason's Arcade on your own PC. They call third-party emulators and mods that keep their own licences. This project ships no game files, BIOS files, Xbox hard-drive images, or copyrighted cover art.
