# bbc-mods TV source patch

`bbc-mods-tv-mod.patch` is the source change for the included `modfiles\mods\custom_radio.dll`.

- Base project: <https://github.com/fxceless/bbc-mods>
- Base commit: `772501c`
- Patched files: `mods/custom-radio/src/icons.rs`, `lib.rs`, `radio.rs`, plus new `pad.rs` and `tv.rs`.

The patch adds the TV page launcher and live picture support:

- `frame_dirs()` looks in `<folder next to the game executable>\PS2VI`, then `<folder next to the game executable>\custom-radios`, then the configured custom-radio folder. For Larp the executable is in `bin\`, so the folder is `bin\PS2VI`.
- Reads `TV-App.txt` for the program started by X on the first TV page. The installed `TV-App.txt` points to `Start-Arcade.cmd`.
- Supports dynamic shared-memory pictures in `Local\PS2VI-TV` from 160x90 up to 3840x2160 (the arcade draws at the game's detected resolution, so it is sharp at 1080p, 1440p, and 4K) and the file fallback `tv-live.rgba`.
- Reopens the shared-memory mapping if the arcade restarts or switches resolution.
- Waits briefly when the writer is copying a new shared-memory picture, and hands out the last picture again when the counter has not moved, so frequent UI updates never drop the TV back to the game's own minigame picture.
- Keeps the game's controller held while the arcade or emulator window is active.
- Polls the configured Arcade key (`PS2VI\Arcade-Key.txt`, default F7 = `0x76`) with `GetAsyncKeyState` and starts `TV-App.txt` when the Arcade is not already running (`PS2VI\arcade-running.on` marker).
- While the arcade or emulator is open on the TV page, takes a native `fwTimer::AddPauseRequest(1)` pause token to freeze the game world, scripts, physics and audio. The camera hook (`camManager::PropagateFrame`) keeps running while paused and reloads the TV picture, so the emulator keeps getting fresh frames. Releases the token when the arcade/emulator closes or the TV page closes. A watchdog releases it if the camera heartbeat stops for 2.5 seconds.

## Apply and build

From a bbc-mods checkout at commit `772501c`:

```
git apply bbc-mods-tv-mod.patch
cargo build --release --manifest-path mods/custom-radio/Cargo.toml
```

Copy `mods/custom-radio/target/release/custom_radio.dll` to the plugin location as `custom_radio.dll`.

SHA-256 of the included build: `683131725bd80bc22ec5b93e88c8efb96ce2fb29434cc6d687ce445fb933199a`

Licence: GNU GPL v3 or later. Full text is in `LICENSE-bbc-mods.txt` and `../../LICENSE-GPL-3.0.txt`.
