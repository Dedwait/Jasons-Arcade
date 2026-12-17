# Optional Xemu TV build (Xbox)

The standard Xemu install sends its picture to a hidden window, and the arcade copies that window to the TV. For direct in-TV output, the arcade can use a patched Xemu build instead, the same way it uses PS2TV for PS2 and Dolphin TV for GameCube / Wii.

## What the patch does

- `xemu-tv-picture.patch` applies to Xemu tag `v0.8.140`.
- In the OpenGL display loop, the finished frame is read straight from the back buffer after the Xbox picture and Xemu overlay are drawn. It is copied to `Local\PS2VI-TV` shared memory at 2560x1440 RGBA with a shadow-only contrast curve (0.35) with clean highlights (covers and the arcade UI are unchanged), with no window capture.
- The header matches PCSX2: magic `P2VT` (`0x54563250`), width, height, frame counter, format `0` (RGBA), then pixels at offset 64.
- The finished window picture is scaled to 2560x1440, flipped to top-down order, and copied with the shadow-only contrast curve (0.35) with clean highlights (covers and the arcade UI are unchanged). The finished frame includes Xemu's picture enhancements and overlay.
- In TV mode, `PS2VI_TV_SNAPSHOT_SAVE` sets a snapshot name that is saved when the window receives a close request; `PS2VI_TV_SNAPSHOT_LOAD` sets a snapshot name that is loaded after startup. `PS2VI_TV_SNAPSHOT_STATUS` receives `saved` or `error` after a save. The Arcade uses these variables for autosave and resume.
- The patch pauses the APU thread in `mcpx_apu_pre_load` (with the BQL released while waiting) and clears the stale idle flag in `mcpx_apu_resume`. During snapshot load, the device reset resumes the APU thread; without this pause the DSP can run with zeroed or partially loaded state and trigger an assertion in `gp_ep.c`.
- `PS2VI_TV_SNAPSHOT_DELETE` names an older snapshot to remove after a successful save, so the Arcade can use a fresh snapshot name each time.
- The TV close-save path skips the optional snapshot thumbnail because the hidden TV window's last surface texture may already be deleted; encoding that thumbnail can assert in `fpng`.
- Output is capped at about 30 pictures a second. It also writes `tv-live.rgba` (8-byte width/height header, then RGBA) every 16th picture as a fallback and for manual checks. The arcade sets `PS2VI_TV_OUT` to that path.
- TV output only turns on when `PS2VI_TV_OUT` is set and non-empty. `PS2VI_TV_OFF=1` turns it off. Normal Xemu use is unchanged when the variable is not set. In TV mode the Xemu window is created hidden, so no window is shown and the arcade does not need to capture or park it.
- While TV output is active, Xemu's DXGI presenter is bypassed so the picture stays on the normal OpenGL back buffer that the patch reads. The display renderer must be OpenGL; set **Display > Renderer** to OpenGL in Xemu if needed.

## Use an existing build

1. Keep your Xemu settings, `bios`, `hdd`, ROMs and covers. Replace `xemu.exe` with the patched executable from the same source build, and keep a backup of the original.
2. If the build uses MSYS2 runtime DLLs, keep those DLLs beside `xemu.exe` in the Xemu folder too (for example `libglib-2.0-0.dll`, `libSDL3.dll`, `libstdc++-6.dll`). A static build needs only the executable.
3. In the arcade's `emulators.json`, set the Xbox entry to direct TV mode:

   ```json
   {
     "name": "Xbox",
     "exe": "D:\\Xemu\\xemu.exe",
     "roms": "D:\\Xemu\\roms",
     "covers": "D:\\Xemu\\covers",
     "kind": "tv",
     "exts": [".iso", ".xiso"],
     "args": ["-dvd_path", "{game}"],
     "icon": "xbox-controller.png"
   }
   ```

4. Start Jason's Arcade from the TV page. The arcade starts Xemu hidden with the game and sends `PS2VI_TV_OUT`; Xemu writes its frames to the TV directly.

To go back to normal window capture, put the original `xemu.exe` back and change `"kind"` to `"window"`.

## Build from source

1. Get Xemu source at tag `v0.8.140`:

   ```bash
   git clone --depth 1 --branch v0.8.140 https://github.com/xemu-project/xemu.git xemu
   cd xemu
   ```

2. From the Xemu source root, apply the patch:

   ```bash
   git apply /path/to/xemu-tv-picture.patch
   ```

3. Build with MSYS2 UCRT64 on Windows. The tested toolchain used:

   ```bash
   pacman -S --needed base-devel \
     mingw-w64-ucrt-x86_64-{gcc,binutils,crt,headers,libgomp,libstdc++,libwinpthread,winpthreads,glib2,gtk3,libnfs,libssh,ninja,pixman,pkgconf,python,sdl3,sdl3-image,libepoxy,zstd,cmake,glslang,libsamplerate,tomlplusplus,xxhash,nlohmann-json}
   ./build.sh -j16
   ```

   The output executable is `build\qemu-system-i386w.exe`. This tested build is OpenGL-only (Vulkan disabled). With Python 3.14 and Meson 1.9.0 the following build-tree adjustments were needed on top of the patch:

   - set an absolute `prefix` in `configs/meson/windows.txt` (for example `prefix = 'C:/xemu-build'`), because Meson rejects `/qemu`;
   - add `-DXBOX=1` to the C/C++ project arguments in `meson.build`, because the native file's `c_args` were not applied;
   - install `pyyaml` into `build/pyvenv` before compiling (`build/pyvenv/bin/python.exe -m pip install pyyaml`), for `subprojects/genconfig`;
   - skip the install-bundle symlinks in `scripts/symlink-install-tree.py` if Windows symlink permission is not available;
   - set `vulkan = not_found` for Windows in `meson.build` to skip the glslang, volk and SPIRV-Reflect CMake subprojects;
   - fetch the `dsp56300` 0.1.3 Windows x86_64 release archive and extract it under `subprojects\dsp56300` if Meson's tar call fails with a `D:` path error.

   `build.sh` is written for `MINGW64`; with UCRT64, `build\qemu-system-i386w.exe` is created but `get_deps.py` looks in `/mingw64/bin`, so copy the UCRT64 runtime DLLs reported by `ldd build/qemu-system-i386w.exe` into the Xemu folder yourself.

4. Copy the built executable into your Xemu folder as `xemu.exe`, keeping the original as a backup. Copy the runtime DLLs beside it if the build is dynamic.

Licence: Xemu is GPL-2.0; this patch is under the same licence. See Xemu's `COPYING`.
