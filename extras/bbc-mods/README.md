# bbc-mods TV source patch

`bbc-mods-tv-mod.patch` is the source change for the included `modfiles\mods\custom_radio.dll` and `modfiles\xinput1_4.dll`.

- Base project: <https://github.com/fxceless/bbc-mods>
- Base commit: `772501c`
- Patched files: `mods/custom-radio/src/icons.rs`, `lib.rs`, `radio.rs`, plus new `pad.rs` and `tv.rs`, and `loader/src/lib.rs`.

The patch adds the TV page launcher and live picture support:

- `frame_dirs()` looks in `<folder next to the game executable>\PS2VI`, then `<folder next to the game executable>\custom-radios`, then the configured custom-radio folder. For Larp the executable is in `bin\`, so the folder is `bin\PS2VI`.
- Reads `TV-App.txt` for the program started by X on the first TV page. The installed `TV-App.txt` points to `Start-Arcade.cmd`.
- Supports dynamic shared-memory pictures in `Local\PS2VI-TV` from 160x90 up to 3840x2160 (the arcade draws at the game's detected resolution, so it is sharp at 1080p, 1440p, and 4K) and the file fallback `tv-live.rgba`.
- Reopens the shared-memory mapping if the arcade restarts or switches resolution.
- Waits briefly when the writer is copying a new shared-memory picture, and hands out the last picture again when the counter has not moved, so frequent UI updates never drop the TV back to the game's own minigame picture.
- Refreshes the live TV picture up to 30 times per second and shares the cached frame by reference, so the picture stays smooth without keeping an extra full-frame copy in memory.
- Keeps the game's controller held while the arcade or emulator window is active.
- Only works while the TV console page is open: the page load wakes the mod, and the mod turns off again when the page closes. With no TV page and no arcade or emulator, the tick returns at once and the camera hook only checks two flags.
- Runs the tick body on one thread at a time, so the script tick's worker threads never race each other, toggle the controller, or refocus the game.
- Polls the configured Arcade key (`PS2VI\Arcade-Key.txt`, default F7 = `0x76`) with `GetAsyncKeyState` at most every 50 ms and starts `TV-App.txt` when the Arcade is not already running (`PS2VI\arcade-running.on` marker). The key file and marker files are cached, not read on every tick.
- Does not write a log line for every screen refresh or served frame; it logs state changes only.
- While the arcade or emulator is open on the TV page, the game keeps running for 5 seconds so the lower settings take effect. Then the game's native `fwTimer` pause token freezes the game world, scripts, physics and audio, and the camera hook keeps reloading the TV picture during the pause. A watchdog removes the token if the camera hook stops running.
- While the arcade or emulator is open on the TV page, lowers Vodka's live graphics settings in memory without a restart or settings-file write: crowd and traffic density go to 25%, draw distance lowers, texture detail goes 2 levels down, the render scale goes to 1/3, ray-traced shadows turn off, and the title's streamed texture budgets are halved. It saves the original values and restores them when the arcade or emulator closes or the TV page closes. The layer patterns are verified before use; a different Vodka build safely disables the layer changes. Frame generation and upscaler mode are left alone.
- The loader (`loader/src/lib.rs`) reuses a mod DLL that another mod folder already loaded (same file name) instead of loading it twice, and catches the title image by DLL notification when another mod replaces the loader's import.

## Apply and build

From a bbc-mods checkout at commit `772501c`:

```
git apply bbc-mods-tv-mod.patch
cargo build --release --manifest-path loader/Cargo.toml
cargo build --release --manifest-path mods/custom-radio/Cargo.toml
```

Copy `loader\target\release\xinput1_4.dll` to the game folder as `xinput1_4.dll` and `mods\custom-radio\target\release\custom_radio.dll` to the plugin location as `custom_radio.dll`.

SHA-256 of the included builds:

- `xinput1_4.dll`: `a0516f35ec2e46b47f426ed64b92d1a44300ce9da80cfb8ceafe3c803e7b6a1c`
- `custom_radio.dll`: `91326e5fd19721f43257749adffa3ad711ce6b28680e00cb8a2773dfbc536c66`

Licence: GNU GPL v3 or later. Full text is in `LICENSE-bbc-mods.txt` and `../../LICENSE-GPL-3.0.txt`.
