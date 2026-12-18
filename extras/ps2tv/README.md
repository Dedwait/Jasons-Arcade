# Optional PS2TV PCSX2 build

Setup always installs the official PCSX2 2.8.2. By default the arcade captures its emulator window for the TV page. That works with standard PCSX2 and matches the working video/pad settings.

For direct in-TV output, the arcade can instead use a patched PCSX2 build:

- `pcsx2-tv-picture.patch` applies to PCSX2 tag `v2.8.2`.
- It adds:
  - a fixed 2560x1440 RGBA frame copy in `Local\PS2VI-TV` shared memory, with a fallback file written to `PS2VI_TV_OUT` (the arcade points this at `PS2VI\tv-live.rgba`); the updated TV mod accepts dynamic frames up to 3840x2160 from the Arcade,
  - a shadow-only contrast curve (0.35) with clean highlights (covers and the arcade UI are unchanged) in the frame copy, and a final present render into that frame, so PCSX2's aspect ratio, resampling, FXAA/ShadeBoost and selected TV shader are kept,
  - an option to turn the copy off with `PS2VI_TV_OFF=1`,
  - `-nogui` window hiding so the main and display windows stay hidden while the TV gets the picture.
- The mod reads the shared memory block (magic `P2VT`, width and height from the header, frame counter, RGBA format). The updated mod accepts any frame from 160x90 up to 3840x2160; the PS2TV patch itself writes 2560x1440.

## Use an existing build

1. Get the custom build's full `bin` folder (the folder that contains `pcsx2-qt.exe`, its Qt/ffmpeg/SDL DLLs, `resources`, `QtPlugins`, and the other runtime files from the same PCSX2 source build).
2. Copy the **contents** of that folder into:

   ```
   <Jasons Arcade>\Emulators\PS2TV\
   ```

   The result must be:

   ```
   Emulators\PS2TV\pcsx2-qt.exe
   Emulators\PS2TV\Qt6Core.dll
   Emulators\PS2TV\resources\...
   ...
   ```

   Do not copy only the patched `pcsx2-qt.exe` into the official PCSX2 folder. Official and locally built PCSX2 binaries can depend on different DLL versions, and mixing them fails to start (for example with `0xc0000139`).
3. Run `Setup.cmd` again. It detects `Emulators\PS2TV\pcsx2-qt.exe` and writes the PS2 entry in `emulators.json` as `kind: "tv"`.
4. Start Jason's Arcade from the TV page. PS2 launches with `-nogui -fastboot` and sends frames directly to the TV.

Setup creates `portable.txt` and portable `inis\PCSX2.ini` for `Emulators\PS2TV\` automatically and copies the PS2 BIOS there, so the optional build uses the same settings as official PCSX2.

The PS2TV patch sends a fixed 2560x1440 RGBA picture with a shadow-only contrast curve (0.35) with clean highlights (covers and the arcade UI are unchanged) through `Local\PS2VI-TV`. The Arcade UI is drawn at the detected game resolution. In controller mode the Arcade runs PS2TV and the game scales the 1440p picture to fit the TV screen, like the other direct TV builds. Official PCSX2 window capture (the default) captures at 2560x1440 and fits the picture to the game screen. When PS2TV is configured and official PCSX2 is available, the Arcade uses official PCSX2 automatically in keyboard/mouse mode only.

To return to official PCSX2, delete the `PS2TV` folder and run `Setup.cmd` again. If you configured the PS2 patch download in `sources.json`, clear `emulatorpatches.ps2.url` first.

## Publish a build for automatic setup

New players do not have the custom build unless they download its patch ZIP beside the main release. You can package all four emulator patch ZIPs once on the PC that has the builds:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\Package-EmulatorPatches.ps1
```

The tool creates `Jasons-Arcade-Patch-PS2TV.zip` (with `pcsx2-qt.exe` and its runtime DLLs at the top level, its source patch in `Patches\`, `README.txt`, and `SHA256SUMS.txt`) beside the release folder, plus the Dolphin, Xemu, and Project64 patch ZIPs. It removes `.pdb` debug symbols, `.bak` backups, logs, `portable.txt`, and local config/save folders. It also prints each SHA-256 hash.

Upload `Jasons-Arcade-Patch-PS2TV.zip` as an asset on a GitHub Release. Then set these fields in `sources.json` under `emulatorpatches.ps2`:

```json
"url": "https://github.com/<owner>/<repo>/releases/download/<tag>/Jasons-Arcade-Patch-PS2TV.zip",
"sha256": "<hash printed by Package-EmulatorPatches.ps1>"
```

When `url` and `sha256` are filled, Setup downloads the ZIP and unpacks it into `Emulators\PS2TV\` when PS2 is selected, and switches PS2 to in-TV mode automatically. Leave `url` empty to disable the download and use official PCSX2 unless a PS2TV copy sits beside `Install.ps1` or a local PS2TV folder exists.

## Build from source

1. Get PCSX2 source at tag `v2.8.2` and its Windows build dependencies (see PCSX2's build guide).
2. From the PCSX2 source root, apply the patch:

   ```
   git apply pcsx2-tv-picture.patch
   ```

3. Build the Release Qt configuration with the PCSX2 build instructions and place the output in a folder with the full runtime files.

Licence: PCSX2 is GPL-3.0-or-later; this patch is under the same licence. See `../../LICENSE-GPL-3.0.txt`.
