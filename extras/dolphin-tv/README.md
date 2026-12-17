# Optional Dolphin TV build (GameCube / Wii)

The standard Dolphin install sends its picture to a hidden window, and the arcade copies that window to the TV. For direct in-TV output, the arcade can use a patched Dolphin build instead, the same way it uses PS2TV for PS2.

## What the patch does

- `dolphin-tv-picture.patch` applies to Dolphin tag `2609b`.
- The Arcade sets `[Interface] ConfirmStop = False` in `Dolphin.ini` before launch, so the exit combo closes Dolphin without an exit confirmation popup.
- The finished picture is rendered through Dolphin's own post-processing path into a 2560x1440 RGBA target, then copied to `Local\PS2VI-TV` shared memory with a shadow-only contrast curve (0.35) with clean highlights (covers and the arcade UI are unchanged), with no window capture. This keeps Dolphin's color correction, gamma, resampling, aspect ratio, and any selected post-processing shader.
- The header matches PCSX2: magic `P2VT` (`0x54563250`), width, height, frame counter, format `0` (RGBA), then pixels at offset 64.
- Output is capped at about 30 pictures a second.
- It also writes `tv-live.rgba` (8-byte width/height header, then RGBA) about twice a second as a fallback and for manual checks. The arcade sets `PS2VI_TV_OUT` to that path.
- TV output only turns on when `PS2VI_TV_OUT` is set and non-empty. `PS2VI_TV_OFF=1` turns it off. Normal Dolphin use is unchanged.
- The custom build disables auto-update (`ENABLE_AUTOUPDATE=OFF`) so the updater does not replace the patched executable.

## Use an existing build

1. Keep your regular Dolphin settings, `Sys`, `Languages`, covers and ROMs. Replace `Dolphin.exe` only with the patched executable from the same source build, and keep a backup of the original.
2. In the arcade's `emulators.json`, set the GameCube / Wii entry to direct TV mode:

   ```json
   {
     "name": "GameCube / Wii",
     "exe": "D:\\Dolphin-x64\\Dolphin.exe",
     "roms": "D:\\Dolphin-x64\\Roms",
     "covers": "D:\\Dolphin-x64\\Covers",
     "kind": "tv",
     "exts": [".iso", ".gcm", ".rvz", ".wia", ".wbfs", ".gcz", ".ciso"],
     "args": ["-b", "-e", "{game}"],
     "icon": "gc-wii-controller.png"
   }
   ```

3. Start Jason's Arcade from the TV page. The arcade starts Dolphin hidden with the game and sends `PS2VI_TV_OUT`; Dolphin writes its frames to the TV directly.

To go back to normal window capture, put the original `Dolphin.exe` back and change `"kind"` to `"window"`.

## Build from source

1. Get Dolphin source at tag `2609b` with its submodules:

   ```bash
   git clone --depth 1 --branch 2609b https://github.com/dolphin-emu/dolphin.git dolphin
   cd dolphin
   git submodule update --init --depth 1 --recursive
   ```

2. From the Dolphin source root, apply the patches:

   ```bash
   git apply /path/to/dolphin-tv-picture.patch
   ```

   If your compiler is Visual Studio 2022 (14.44) rather than Visual Studio 2026, also apply the build compatibility patch. It only bypasses Dolphin's "Please update your build environment" check in `Source/PCH/pch.h`; the patched build was tested with VS 2022 Build Tools 14.44.

   ```bash
   git apply /path/to/vs2022-build-compat.patch
   ```

3. Configure and build Release with Ninja, after loading the VS x64 environment (`vcvars64.bat`) and putting CMake and Ninja on `PATH`:

   ```bash
   cmake -S . -B build -G Ninja ^
     -DCMAKE_BUILD_TYPE=Release ^
     -DCMAKE_TOOLCHAIN_FILE=CMake/DolphinToolchain.cmake ^
     -DARCH=x86_64 ^
     -DENABLE_TESTS=OFF ^
     -DUSE_DISCORD_PRESENCE=OFF ^
     -DENABLE_AUTOUPDATE=OFF
   cmake --build build --target dolphin-emu
   ```

   The executable is `build\Binaries\Dolphin.exe`. Keep the Qt DLLs, `QtPlugins`, `Sys`, `Languages`, and `qt.conf` from the same Dolphin folder beside it.

4. Copy the built `Dolphin.exe` into your Dolphin folder, keeping the original as a backup.

Licence: Dolphin is GPL-2.0-or-later (aggregate GPLv3-compatible); this patch is under the same licence. See `../../LICENSE-GPL-3.0.txt` and Dolphin's `COPYING`.
