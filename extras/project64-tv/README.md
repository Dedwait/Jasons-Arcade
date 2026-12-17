# Optional Project64 TV plugin (Nintendo 64)

The standard Project64 install sends its picture to a hidden window, and the arcade copies that window to the TV. For direct in-TV output, the arcade can use Project64 with a patched GLideN64 graphics plugin instead, the same way it uses PS2TV for PS2 and Dolphin TV / Xemu TV for their systems.

Only `GLideN64.dll` is replaced. Project64 itself, N-Rage Input, RSP, ROMs, saves and the rest of the Project64 folder stay unchanged.

## What the patch does

- `gliden64-tv.patch` applies to GLideN64 commit `c36ffa97f7f6780de395cdfe1ce6735cf590b204` (`c36ffa9`), the revision bundled with Project64 3.0.1.5664-2df3434.
- In `WindowsWGL::swapBuffers()`, the finished OpenGL frame is read from the default framebuffer after `SwapBuffers` (the same `GL_FRONT` buffer GLideN64 uses for screenshots). The readback is copied to a worker-thread buffer, so the emulator thread only pays for the readback and keeps running smoothly.
- The worker thread scales the window picture to 2560x1440 RGBA with bilinear filtering, flips it to top-down order, and copies it with a shadow-only contrast curve (0.35) with clean highlights (covers and the arcade UI are unchanged). The finished frame after swap already includes GLideN64's graphics enhancements.
- Frames go to `Local\PS2VI-TV` shared memory with the same header as PCSX2: magic `P2VT` (`0x54563250`), width, height, frame counter, format `0` (RGBA), then pixels at offset 64. Output is capped at about 30 pictures a second.
- It also writes `tv-live.rgba` (8-byte little-endian width/height header, then RGBA) every 16th picture as a fallback and for manual checks. The arcade sets `PS2VI_TV_OUT` to that path.
- While TV output is active the Project64 game window is hidden (`SW_HIDE` at plugin start and on every swap, so it stays hidden if Project64 shows it again). No window capture or window parking is needed.
- TV output only turns on when `PS2VI_TV_OUT` is set and non-empty. `PS2VI_TV_OFF=1` turns it off. Without the variable Project64 renders into its normal window as before.
- The WTL settings dialog is still built and works. `GLideN64.ini` settings are unchanged. The patch also adds a missing `<chrono>` include in `Log.cpp` so the source builds with Visual Studio 2022 (MSVC 14.44).

Tested with Project64 3.0.1.5664-2df3434 and Super Smash Bros. (USA): 2560x1440 frames at about 28 fps, all Project64 windows hidden, fallback file about 14.7 MB.

## Use a built DLL

1. Keep your existing Project64 settings, ROMs, saves and plugins. Back up `Plugin\GFX\GLideN64\GLideN64.dll` (for example to `GLideN64.dll.bak`).
2. Copy the patched 32-bit `GLideN64.dll` into `Plugin\GFX\GLideN64\`, beside `GLideN64.ini` and `GLideN64.custom.ini`.
3. In the arcade's `emulators.json`, set the Nintendo 64 entry to direct TV mode:

   ```json
   {
     "name": "Nintendo 64",
     "exe": "C:\\Program Files (x86)\\Project64 3.0\\Project64.exe",
     "roms": "C:\\Program Files (x86)\\Project64 3.0\\roms",
     "covers": "D:\\Vodka\\PS2VI\\Arcade\\covers-n64",
     "kind": "tv",
     "exts": [".z64", ".n64", ".v64"],
     "args": ["{game}"],
     "icon": "n64-controller.png"
   }
   ```

   The arcade launcher uses paths from your own install and `emulators.json`; `auto_crop` is only used by window capture and is ignored in `tv` mode.
4. Start Jason's Arcade from the TV page. The arcade starts Project64 hidden with the ROM and sends `PS2VI_TV_OUT`; the patched plugin writes the frames to the TV directly.

To go back to normal window capture, put the original `GLideN64.dll` back and change `"kind"` to `"window"`.

## Build from source

1. Get GLideN64 at the exact Project64 commit:

   ```bash
   git clone https://github.com/gonetz/GLideN64.git gliden64
   cd gliden64
   git checkout c36ffa97f7f6780de395cdfe1ce6735cf590b204
   ```

2. From the GLideN64 source root, apply the patch:

   ```bash
   git apply /path/to/gliden64-tv.patch
   ```

3. Build the 32-bit WTL plugin with Visual Studio 2022 Build Tools:

   ```bat
   call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvarsall.bat" x86
   cd projects\msvc
   msbuild GLideN64.sln /p:Configuration=Release_wtl /p:Platform=Win32 /m
   ```

   The output is `projects\msvc\bin\Win32\Release_wtl\GLideN64.dll`.

   The WTL settings dialog needs the ATL headers (`atlbase.h`). If the build reports `Cannot open include file: 'atlbase.h'`, open Visual Studio Installer, modify Build Tools, and add **C++ ATL for latest v143 build tools (x86 & x64)** (`Microsoft.VisualStudio.Component.VC.ATL`). The tested toolchain was MSVC 14.44 together with the Windows 11 SDK.

4. Copy `projects\msvc\bin\Win32\Release_wtl\GLideN64.dll` into `Plugin\GFX\GLideN64\` as described above, keeping a backup of the original.

Licence: GLideN64 is GPL-2.0; this patch is under the same licence. Project: <https://github.com/gonetz/GLideN64>. See `../../LICENSE-GPL-3.0.txt` and the GLideN64 `LICENSE` file.
