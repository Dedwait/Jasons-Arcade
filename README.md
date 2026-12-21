# Jason's Arcade

**Version 0.8.5**

Jason's Arcade is a set of emulators patched to work inside Jason's TV. Play classic games right in the comfort of Jason's living room! Currently includes: Project64, PCSX2, Xemu and Dolphin. Also included is the amazing ViceTube, which let's you watch YT videos with a Vi themed interface, related content, and great controls! Emulators and ViceTube can also be toggled into fullscreen mode.

- Pauses your main game while you use
- Installer makes setup a breeze
- Watch any videos YT has to offer
- Play the 3rd game inside the 6th game...inception!
- Watch related Vi content inside the main Vi game! More inception!
- Comes with Uninstaller just in case
- Keyboard, mouse and Controller supported
- Will be updating soon with more emulators
- Works with Larp, Vodka and many other layers

Nothing here includes games, console BIOS files, Xbox hard-drive images, or emulator installers. Setup downloads the official emulator releases for the emulators you select, checks their hashes, applies the patched TV builds from separate per-emulator patch ZIPs, and links you to the pages for BIOS and ROM files you must supply from hardware/games you own.

## What Setup does, in order

Double-click **`Setup.cmd`**. It runs 11 steps:

1. **Choose Vodka, Larp, or another compatibility layer and your folders.** Setup asks:
   - `1` = **Vodka** (the folder that has `vodka.exe`)
   - `2` = **Larp** (the folder that has `bin\larp.exe`)
   - `3` = **Other** (a different compatibility layer). Setup asks for the folder location and the name of the exe you use to run the game, for example `victory.exe` or `somerandomcompatibilitylayer.exe`.

   Setup does not ask you to browse for the arcade data folder. It creates a **`Jasons Arcade`** folder 1 level above the compatibility folder, beside the game folder, with all its subfolders:
   - `D:\TEST\Vodka` -> `D:\TEST\Jasons Arcade`
   - `D:\Larp` -> `D:\Jasons Arcade`
   - `D:\TEST\OtherLayer` -> `D:\TEST\Jasons Arcade`
   - If `Jasons Arcade` is already a folder there, Setup reuses it. If that name is taken by a file, Setup uses a free name such as `Jasons Arcade Data`.
2. **Choose the emulators to install.** Setup lists all available emulators (`GameCube / Wii`, `N64`, `Xbox`, `PS2`), each with `[Y/N]`. Type `Y` to install an emulator or `N` to skip it. Press Enter to use the default (`Y`). Setup needs at least one emulator, and it downloads, configures, and patches only the emulators you chose. With `-Emulators` or `-Yes`, Setup does not ask; it uses the command-line list or all four.
3. **Basic package and play options.** Installs the arcade, TV mod, launchers, and the adjacent data folder with `ROMS`, `Covers`, `Emulators`, `runtime`, and `cache` folders (`Backups` is created when a file is replaced). ROMs survive game updates because they live outside the game folder.
   - **Controller mode** is the default. Setup does not ask for a keyboard hotkey in controller mode. Start Jason's PS5, then press the **X button on your controller**.
   - **Keyboard and mouse mode** is optional. If selected, Setup asks which keyboard key opens Jason's Console (default **F7**). Safe choices are F7, F11, F12, Pause, and ScrollLock. The setup plan shows the answer as `Press F7 on your keyboard` (with your chosen key).
4. **Check Python.** Uses a Python that already has the arcade packages, or downloads a portable Python runtime into `runtime\python` and installs the packages there.
5. **Download the selected emulators.** Shows the official emulator pages, then downloads the official releases in `sources.json` for the emulators you selected, verifies their SHA-256 hashes, and unpacks them:
   - PCSX2: <https://pcsx2.net/downloads/>
   - Xemu: <https://xemu.app/>
   - Project64: <https://www.pj64-emu.com/>
   - Dolphin: <https://dolphin-emu.org/download/>

   Setup also downloads the ViceTube tools (`yt-dlp.exe` and `ffmpeg.exe`, with SHA-256 checks) into `PS2VI\Arcade\bin\`. The **ViceTube** tile on the emulator carousel uses them to play videos straight to the TV picture.
6. **Apply settings to the selected emulators.** Writes portable settings for each selected emulator (PCSX2 and PS2TV, Xemu, Project64), including controller or keyboard bindings. When GameCube / Wii is selected, it writes Dolphin's `Dolphin.ini` and `GFX.ini` (1080p internal, 2560x1440 window, background input, autosave hotkeys, and `ConfirmStop = False`) and copies the starter controller files (`GCPadNew.ini` and `WiimoteNew.ini`) to `%APPDATA%\Dolphin Emulator\Config\` when they are not there yet (existing files are kept so controller changes stay). It also writes `emulators.json` with all selected emulators in direct in-TV mode. Setup skips every emulator you did not select.
7. **PS2 BIOS.** PCSX2 needs a PS2 BIOS dumped from a PlayStation 2 console you own. Setup asks whether you own a PS2 and have the right to use the BIOS.
   - If you answer No, Setup tells you where to add the BIOS file later (`Emulators\PCSX2\bios\`) and moves to the next step.
   - If you answer Yes, Setup asks whether it should download the PS2 BIOS pack from SourceForge:
     - <https://sourceforge.net/projects/ps2-bios/>
     - Press Y and Setup extracts `scph39001.bin` (about 4 MB) into `Emulators\PCSX2\bios\` (and the PS2TV `bios` folder when PS2TV is present).
     - Press N and Setup pauses while you copy your own PS2 BIOS `.bin` file (about 4 MB) into `Emulators\PCSX2\bios\`. Press Y when you are finished.
   - With `-Yes`, Setup asks no questions and does not download the BIOS; add the file yourself.
8. **Xbox BIOS and files.** Xemu needs three files dumped from an Xbox console you own: a Flash ROM (BIOS), a 1.0 MCPX boot ROM, and an Xbox hard disk image. Setup asks whether you own an Xbox and have the right to use those files.
   - If you answer No, Setup tells you where to add the files later (`Emulators\Xemu\bios\` and `Emulators\Xemu\hdd\`) and moves to the next step.
   - If you answer Yes, Setup asks whether it should download the Xbox files pack from GitHub:
     - <https://github.com/K3V1991/Xbox-Emulator-Files>
     - Press Y and Setup downloads `Xbox-Emulator-Files.zip` (about 795 MB), checks its hashes, and copies `mcpx_1.0.bin` and `bios_retail_4627.bin` (from `Complex_4627.bin`) into `Emulators\Xemu\bios\` and `xbox_harddisk.qcow2` into `Emulators\Xemu\hdd\`. Unpacking needs about 1 GB of free space while it runs; Setup deletes the ZIP from the cache after it copies the files.
     - Press N and Setup pauses while you copy your own files into `Emulators\Xemu\bios\` and `Emulators\Xemu\hdd\`. Press Y when you are finished.
   - Setup finds files with other names in those folders, moves/copies them to the right names, and updates `xemu.toml`.
   - With `-Yes`, Setup asks no questions and does not download the files; add them yourself.
9. **Games (ROMs).** Points you to <https://vimm.net/vault>. On that page:
   - Select the appropriate console on the left side (PlayStation 2, Xbox or N64).
   - Choose a title using the alphabet at the top, or from the popular options below.
   - Choose the correct file type, and check the national flag next to the release name to make sure it is the correct region (for example, the US flag means the game is meant for North America and is playable in English).
   - Download **one game at a time**, and only games you legally own. Put the files directly in the matching folder:
   - PS2: `ROMS\PS2` (`.iso`, `.chd`, `.img`, `.bin`)
   - Xbox: `ROMS\Xbox` — **XISO files only** (`.xiso` or `.xiso.iso`). Raw Xbox `.iso` dumps usually will not boot in Xemu; convert them to XISO first.
   - Nintendo 64: `ROMS\N64` (`.z64`, `.n64`, `.v64`)
   - GameCube / Wii: `ROMS\GameCube` (`.iso`, `.gcm`, `.rvz`, `.wia`, `.wbfs`, `.gcz`, `.ciso`)
10. **Apply the emulator patches.** Setup applies the TV patch for each emulator you selected. Each emulator has its own patch ZIP: `Jasons-Arcade-Patch-PS2TV.zip`, `Jasons-Arcade-Patch-Dolphin.zip`, `Jasons-Arcade-Patch-Xemu.zip`, and `Jasons-Arcade-Patch-Project64.zip`. Setup finds each ZIP beside `Install.ps1` (or in its parent folder), or downloads it from the release asset URL in `sources.json` with a SHA-256 check. It copies the patched build into `Emulators\` (replaced files are backed up) and copies the source patch and notes into `Emulator Fixes\Patches\`. These builds include the 2560x1440 direct-to-TV output, the 0.35 contrast curve, and the Xemu snapshot save/load/delete and APU fixes. Emulators you did not select get no patch.
11. **Check and finish.** Refreshes Dolphin controller/settings files (when GameCube / Wii is selected), verifies the selected patched builds, arcade, autosave code, and `emulators.json`, and shows which BIOS/Xbox files are found or still missing.

You can skip a BIOS step and run `Setup.cmd` again later. Setup keeps your `ROMS`, emulators, and existing settings, and backs up files it changes under `Backups\<date-time>\`.

If Windows blocks a file downloaded from the internet, right-click the ZIP before extracting, open **Properties**, and select **Unblock**.

Setup does not need administrator rights. It writes only into the chosen game folder and the chosen Jason's Arcade folder. If the game folder is in a protected place (for example `Program Files`), Setup stops before downloading and tells you; move the game to a writable folder or run Setup as administrator.

## Resolution: lower emulator rendering, scaled to fit the screen

Setup installs for 1080p, 1440p, and 4K screens. Each time you press Play on a game, the Arcade sets the emulators' internal resolutions and Project64 windows to save VRAM, and the TV picture is fitted to the game's screen with its aspect ratio kept:

- Detection order for the arcade UI size: `GAME_RESOLUTION`, `LARP_RESOLUTION`, or `VODKA_RESOLUTION` environment variable, then the newest `[picture] resolution = WxH` in the game's `data\<id>\settings.ini` (or `%LOCALAPPDATA%\larp\data\...` for Larp), then the Windows desktop resolution.
- **PCSX2:** internal `UpscaleMultiplier` / `upscale_multiplier` = 3 (3x native, 1080p).
- **Xemu:** `[display.quality] surface_scale` = 2 (1280x960 internal), and `[display.window] startup_size = '2560x1440'` with a 2560x1440 window.
- **Project64:** GLideN64 windowed/fullscreen and the ROM browser window are set to 1920x1080.
- **Dolphin:** `InternalResolution` = 3 (1080p internal), window 2560x1440, and `HotkeysRequireFocus = False` so the Arcade can autosave.
- The Arcade draws its own UI on a 1920x1080 canvas and outputs scaled frames at the detected game resolution (up to 3840x2160). The TV mod accepts dynamic frame sizes. Window-capture fallback captures the emulator window and fits the picture to the game screen.
- In controller mode, emulator windows are moved off-screen while they start and capture connects, then moved behind the game so they do not pop up in front.

The optional custom PS2TV build outputs its fixed 2560x1440 shared-memory picture with a shadow-only contrast curve (0.35) with clean highlights (covers and the arcade UI are unchanged), like the other direct TV builds. The TV scales it to the TV screen. When PS2TV is configured and an official PCSX2 is available, the Arcade automatically uses official PCSX2 window capture instead of PS2TV in keyboard/mouse mode only. See `extras\ps2tv\README.md`.

## Keyboard and mouse mode (optional)

When keyboard/mouse mode is selected, Setup writes `PS2VI\Arcade\settings.json` and `PS2VI\Arcade-Key.txt` and enables keyboard bindings in the emulators:

- **Arcade key:** choose any unused key (default **F7**, also F11, F12, Pause, ScrollLock). Press it in the game to open the Arcade, and press it while an emulator is running to close the emulator and return to the Arcade. The game's controller X button is not needed.
- **Arcade keyboard controls:** arrows or A/D choose, Enter/Space select, Shift+Enter start fresh, Backspace/Esc back.
- **PCSX2:** arrows D-pad; I/L/K/J Triangle/Circle/Cross/Square; Backspace Select; Enter Start; Q/1/E/3 L1/L2/R1/R2; 2/4 L3/R3; WASD left stick; TFGH right stick; left/right mouse buttons map to R1/R2; mouse pointer movement maps to the right stick.
- **Project64 (N-Rage):** keyboard replaces XInput for controller 1; arrows D-pad, Enter Start, Z/X/C/A etc. map the N64 buttons, WASD/TFGH sticks, Q/E L/R triggers. N64 mouse aiming is not configured.
- **Xemu:** the keyboard is bound to controller port 1 with Xemu's built-in keyboard layout; Xemu does not support mouse controller mapping, so this is keyboard only.

In keyboard/mouse mode the emulator window is brought to the foreground so it receives keyboard and mouse input. For PS2, if only the optional PS2TV build is configured, the Arcade automatically falls back to official PCSX2 window capture because PS2TV's hidden window cannot receive keyboard/mouse focus.

To switch back to controller mode, run `Setup.cmd` again and choose controller mode (or pass `-KeyboardMouse:$false` on the command line). Setup removes the keyboard bindings it added and restores the controller mappings.

## Where files go

Each emulator gets its own directory under `Emulators` (`PCSX2`, `Dolphin`, `Xemu`, `Project64`, and `PS2TV`). ROMs are kept in one shared `ROMS` folder with one subfolder per console: `ROMS\PS2`, `ROMS\Xbox`, `ROMS\N64`, and `ROMS\GameCube`. ROMs are outside the game folder, so game updates do not delete them.

For **Vodka** (`D:\Vodka`):

```
D:\Vodka\
  PS2VI\                  TV mod data, arcade, Arcade-Key.txt, Start-Arcade.cmd, TV-App.txt
  xinput1_4.dll           mod loader
  bbc_mods.dll            bbc-mods loader
  mods\custom_radio.dll   Custom Radio + TV mod (GPL-3.0-or-later)
D:\Jasons Arcade\
  Emulators\PCSX2\        official PCSX2 2.8.2, portable
  Emulators\Dolphin\      official Dolphin 2609b with the patched Dolphin TV build
  Emulators\Project64\    Project64 3.0.1, portable configs, patched GLideN64 TV plugin
  Emulators\Xemu\         Xemu 0.8.141, patched Xemu TV build, portable xemu.toml
  Emulators\PS2TV\        patched PCSX2 TV build
  Emulator Fixes\        source patches and notes for the selected emulators
  ROMS\PS2\               PS2 games (ISO/CHD/IMG/BIN)
  ROMS\Xbox\              Xbox XISO games (.xiso / .xiso.iso)
  ROMS\N64\               Nintendo 64 games (Z64/N64/V64)
  ROMS\GameCube\          GameCube and Wii games (ISO/GCM/RVZ/WIA/WBFS/GCZ/CISO)
  Covers\                 downloaded cover art cache
  runtime\python\         portable Python runtime (when installed)
  cache\                  downloaded emulator archives and logs
  Backups\                old files replaced by Setup
```

For another compatibility layer, Setup puts `PS2VI` and the two loader DLLs next to the chosen executable. `mods\custom_radio.dll` goes in the game root's `mods` folder. If the executable is inside a `bin` folder, Setup treats the folder above `bin` as the game root; the automatic arcade data folder is 1 level above that game root.

For **Larp** (`D:\Larp`), the loader files go in `bin\` and plugins go in the root `mods\` folder, so the TV mod finds `PS2VI` next to `larp.exe`:

```
D:\Larp\bin\
  PS2VI\                  TV mod data, arcade, Arcade-Key.txt, Start-Arcade.cmd, TV-App.txt
  xinput1_4.dll           mod loader
  bbc_mods.dll            bbc-mods loader
D:\Larp\mods\
  custom_radio.dll        Custom Radio + TV mod (GPL-3.0-or-later)
D:\Jasons Arcade\         same data folder as above
```

If a file with the same name already exists in the game folder, Setup saves the old one in `Backups\<date-time>\` before replacing it.

## Playing

1. Start Vodka or Larp.
2. Open the TV page (the page where X normally starts the TV minigame).
3. Start Jason's PS5, then press the **X button on your controller**, or press your keyboard hotkey, to start Jason's Arcade.
4. Arcade controls:

| Screen | Controls |
| --- | --- |
| Emulators | Left/Right choose, LB/RB first/last, **A** open, **B** return to the game |
| Games | Left/Right choose, LB/RB first/last, **A** loads the last autosave (or plays from the start if none exists), **X** or Shift+Enter starts fresh, **B** back to emulators |
| In a game | Hold **LT + Down** for 1 second on the controller, or press your **Arcade key**, to close the emulator and return to the arcade |
| In a game | Hold **LB + RB + L3 + R3** for 2 seconds to close the emulator and return to the game |
| In an emulator | Press **F11** to switch between the in-game TV picture and true fullscreen on the screen you are using; press **F11** again to return to the TV |
| In ViceTube | Press **F** while a video plays, or the controller **View** button on any ViceTube screen, to switch between the in-game TV picture and true fullscreen; **F11** also still works |
| Xbox (Xemu) | Opens in true fullscreen by default on the screen you are using; press **F11** to show it on the in-game TV picture instead |

You can also use the mouse on the Emulators and Games screens, in both controller and keyboard/mouse mode. A drawn white pointer moves with the mouse and hides after 4 seconds without movement. Move the pointer onto a side card and hold it there for a moment: that card jumps to the middle with the pink glow. Keep the pointer at the side and the cards cycle; move the pointer to the middle over the card you want to stop the cycle, then click it to open it (open a game, start ViceTube, or open the game list). Clicking a side card also chooses it. The mouse Back side button (button 4) goes back, like **B** (Games to Emulators, Emulators to the game page). The mouse speed is the same `PS2VI\Arcade\mouse-speed.txt` setting as ViceTube.

All four emulators autosave when the Arcade closes them: PS2 saves a state on shutdown, Xemu saves a snapshot, Project64 presses F5, and Dolphin presses Shift+F1. The game screen in the Arcade shows whether a game has an autosave: **A** loads the last autosave, and **X** starts fresh. Autosave markers are kept in `PS2VI\Arcade\autosaves\`. Official PCSX2 runs in window-capture mode: the Arcade captures the hidden emulator window and puts it on the TV. A custom PS2TV build sends frames directly to the TV through shared memory.

While the Arcade or an emulator is open on the TV page, the TV mod lowers Vodka's live graphics settings in memory to save VRAM and CPU, without writing `settings.ini` or restarting Vodka. It sets crowd and traffic density to 25%, lowers draw distance, and sets texture detail 2 levels down. It also lowers the render scale to 1/3, turns ray-traced shadows off, and halves the title's streamed texture budgets. The TV picture refreshes up to 30 times per second. The game keeps running for 5 seconds while the lower settings take effect. Then the game's native pause token freezes the game world, scripts, physics and audio, so the emulator does not fight the main game for resources. The TV picture stays live while the game is paused. Closing the Arcade or the emulator, or leaving the TV page, restores the saved Vodka settings. A different Vodka build safely disables the layer changes.

**True fullscreen:** press **F11** while an emulator is open (in ViceTube press **F** while a video plays, the controller **View** button, or **F11**) to show the same live picture on the whole screen you are using (the monitor with the active window), with no border and no window frame. Press **F11** again to hide it and return to the in-game TV picture. This works for window-capture and direct-TV emulators, and for ViceTube. The fullscreen window does not take focus and lets mouse clicks pass through, so the emulator keeps keyboard and mouse input. The Arcade program reads **F11**, so keep the Arcade open while you use it. On ViceTube, the controller **View** button (the two overlapping squares button) also switches true fullscreen on and off. Xbox (Xemu) turns true fullscreen on by itself when a game starts and off when Xemu closes. Press **F11** once to show Xbox on the in-game TV picture instead.

## ViceTube on the TV

The last tile on the emulator carousel is **ViceTube**. Press **A** on it or click it with the mouse to open the ViceTube search screen.

The mouse works on every ViceTube screen in both controller mode and keyboard/mouse mode. ViceTube reads the mouse with Windows raw input, so it works even while the game hides or locks the Windows pointer. ViceTube draws its own white pointer arrow on the TV picture when you move the mouse; the pointer hides after 4 seconds without mouse movement. Move it over a keyword bubble, a keyboard key, a preview, a side video or a result row to highlight it, and click with the left button to choose it. Click the search bar on the search screen to wake the keyboard. The mouse Back side button (button 4) works like B on every ViceTube screen: while a video plays it goes back to the results or search screen, on the results screen it goes back to search, while searching or loading it cancels, and on the search screen it returns focus to the keyboard or hides the keyboard. It does not close ViceTube. The pointer moves at 4x the mouse movement. To change the speed, create `PS2VI\Arcade\mouse-speed.txt` with a number from 0.25 to 20 (for example `6`) and reopen ViceTube. Moving the mouse only redraws the pointer over the current picture, so it stays responsive even while the side videos play.

- **Search:** the on-screen keyboard works with the controller. Type with the real keyboard in keyboard/mouse mode, or click keys with the mouse. The keyboard starts hidden; press **A**, **Y** or a direction on the controller, type, or click to show it. It hides by itself after 5 seconds without input; press **Y** or type to bring it back. On the search screen the search bar sits in the top row beside the logo, and its right end is 90 px from the right edge (the same as the logo's left edge from the left edge). Below it is a row of clickable keyword bubbles (Vodka, Gaming, GTA 6, Sports, Music, Sexy Girls, Podcasts, Funny Videos, Things Blowing Up), centered in one row with even spacing, that start a search for that word. The **Vodka** bubble searches for "Vodka GTA 6": the 6 most viewed videos from today (Today filter, ranked by views) are at the top, and scrolling down loads this week's most viewed "Vodka GTA 6" videos (This week filter, ranked by views) without duplicates. Press up from the top keyboard row to select a bubble; left and right choose a bubble, A (or Enter) searches for it, and down or B returns to the keyboard. You can also click a bubble with the mouse. Press **Search**, the **Menu** button on the controller, or Enter to run the search. Below the keyboard are 6 video previews: move down from the bottom keyboard row to choose one, and press **A** (or **Menu**) to play it. The selected preview grows 5% and has a pink outline. The leftmost preview is always `https://www.youtube.com/watch?v=JcNo9seBYdc` ("VODKA 8.0 CHANGED EVERYTHING! MASSIVE FPS BOOST! RTX 5060 | GTA VI" by Alltar). The middle four are the next most viewed "GTA 6" results YouTube returns for today (Today filter, ranked by views). The far-right preview is the most viewed video of the day related to "Vodka GTA 6" (Today filter, ranked by views). The 6 previews refresh once a day and are saved in `youtube-cache\previews.json`; if the lookup fails, the last saved list or the built-in fallback list is used. On the left and right of the search screen, in the open areas beside the keyboard, two muted looping YouTube Shorts play in rounded frames: `yY1HpajYFAk` on the left and `j8qti9oJ0GY` on the right. Until each video starts, a still of its first frame (`youtube-side-left.jpg`, `youtube-side-right.jpg`) shows in its frame. The left frame lines up with the left edge of the first preview; the right frame lines up with the right edge of the sixth preview. They pause while you are on other screens. The side videos are clickable and can be selected with the controller: move left from the left edge of the keyboard for the left video, or right from the right edge for the right video, or press down on the far left keyword bubble for the left video and down on the far right bubble for the right video, or press up on the first preview for the left video and up on the sixth preview for the right video. The selected side video gets a pink outline. Press **A** (or Enter) on it, or click it with the mouse, to play that YouTube video in ViceTube. Press **B** (or move back toward the keyboard, the bubble, or the preview) to return.
- **Results:** thumbnails, titles, channels, and durations. The search starts with about 60 results and loads more in batches as you scroll down (up to 300), so the same relevance order stays at the top. The results counter (for example `54 / 60`) sits at the bottom right, and `Loading more...` sits at the bottom left while the next batch loads. Choose a video and press **A** (or **Menu**) to play it. Press **Y** to search again, or **B** to go back to the search screen.
- **Watching:** the video goes straight into the TV shared memory (`Local\PS2VI-TV`) at your game's resolution (2560x1440 on a 1440p setup), with no window and no capture. `yt-dlp` picks a stream this PC can decode smoothly: 1440p AV1 or 30 fps VP9 when available, otherwise 1080p H.264/VP9 up to 60 fps (60 fps 1440p VP9 decodes too slowly and causes stutter). FFmpeg decodes it; sound plays through Windows audio. Video frames follow the audio playback clock, so picture and sound stay together. On the in-game TV picture, videos play at up to 30 fps: 30 fps sources stay at 30 fps, and faster sources are thinned to 30 fps. Turn on **60 fps mode** (press **P**, or the controller **Y** button, while a video plays) to play at up to 60 fps in true fullscreen (**F** while a video plays, controller **View**, or **F11**). 60 fps mode picks a 60 fps stream when one is available (1440p AV1 or 1080p H.264), and goes back to 30 fps when fullscreen is off. If the decoder falls far behind, playback restarts from the current picture position. The game's own audio stays paused while the TV page is active.
- **Controls while watching:** A / X / Menu (Start) or Space play/pause, B or Esc back to results, D-pad / stick Left-Right or LB / RB skip back/forward 15 seconds, hold **LT / RT** to rewind or fast forward, Up / Down or right stick up/down change volume. Press **P** or the controller **Y** button to switch 60 fps mode on and off; it only plays at up to 60 fps while true fullscreen is on. Press **F** while a video plays (or the controller **View** button, the two overlapping squares button, unused elsewhere in ViceTube; the **View** button works on every ViceTube screen; **F11** also still works) to switch true fullscreen on and off. The hint bar shows **F** with a small keyboard icon, then **or**, **View** with a small controller icon, then **Fullscreen**; in true fullscreen it also shows the same for 60 fps: **P** with a keyboard icon, **or**, **Y** with a controller icon, then **60 FPS off/on** with the active word in blue. Keyboard keys (**F**, **P**, **F7**) sit in a square chip with slightly rounded corners; controller buttons stay round. The 60 fps hint is hidden on the in-game TV picture, where 60 fps mode does not run. Pausing shows the controls bar; when you unpause, it disappears at once. Moving the mouse or clicking also shows the bar (Back, Play/Pause, progress bar, fullscreen hints); click the bar to seek. The bar hides after 3 seconds. If a video shows no picture at first, ViceTube resolves a fresh stream and tries again up to two times, with a simpler 1080p stream on the last try.
- **Close ViceTube:** hold **LT + Down** for 1 second, hold **LB + RB + L3 + R3** for 2 seconds, or press your Arcade key (F7 by default). This closes ViceTube and the Arcade together and returns straight to the main game. Leaving the TV page also closes it.

The ViceTube tools are downloaded by Setup into `PS2VI\Arcade\bin\`; the tile appears only when both `yt-dlp.exe` and `ffmpeg.exe` are there. The video site changes from time to time; if videos stop loading, update `yt-dlp.exe` in that folder from <https://github.com/yt-dlp/yt-dlp/releases>. If YouTube asks for cookies, ViceTube uses the local Firefox cookies automatically, or a cookie file at `PS2VI\Arcade\cookies.txt` (or the path in the `JASONS_ARCADE_COOKIES` environment variable). If the cookie source cannot load, it retries without cookies.

## Emulator settings in detail

### PCSX2 (PS2)

- Portable mode (`portable.txt` beside `pcsx2-qt.exe`); settings in `inis\PCSX2.ini`.
- Matches the working setup: 3x upscale (1080p internal), 16:9, right crop 3, 16:9 FMV aspect, fast boot, SDL/XInput controller mappings, save-state-on-shutdown.
- BIOS: put one PS2 BIOS `.bin` in `Emulators\PCSX2\bios\`. Setup fills `Filenames/BIOS` when it finds a 4 MB `.bin` file. If you have a different filename, rerun Setup; otherwise choose it once in PCSX2's **Settings > BIOS**.

### Xemu (Xbox)

- Portable `xemu.toml` beside `xemu.exe`; 16:9 UI, background input capture, controller driver for port 1.
- The Arcade opens Xbox in true fullscreen by default when a game starts and turns fullscreen off when Xemu closes. Press **F11** to show the in-game TV picture instead, or set `"start_fullscreen": false` in the Xbox entry of `PS2VI\Arcade\emulators.json`.
- Controller mode: `port1 = ''` so Xemu auto-binds a connected Xbox-layout controller. If your controller is not seen, open `xemu.exe` once and pick it in **Settings > Input**.
- Keyboard mode: `port1 = 'keyboard'`.
- BIOS/HDD paths are updated by Setup; keep the three files listed in Step 8.
- ROMs must be XISO files in `ROMS\Xbox` (`.xiso` or `.xiso.iso`). Raw Xbox `.iso` dumps usually will not boot in Xemu.

### Project64 (Nintendo 64)

- Portable configs in `Emulators\Project64\Config\`; GLideN64 settings in `Plugin\GFX\GLideN64\GLideN64.ini`.
- Controller mode: N-Rage XInput enabled. Keyboard mode: N-Rage keyboard controls enabled with the mapping listed above.
- No N64 BIOS file is needed. Put N64 games in `ROMS\N64`.

### Dolphin (GameCube / Wii)

- Setup downloads Dolphin 2609b, applies the patched `Dolphin.exe` for direct in-TV output, and copies the starter controller files `GCPadNew.ini` and `WiimoteNew.ini` from `config\` to `%APPDATA%\Dolphin Emulator\Config\`. Existing files are kept, so your controller changes stay.
- Setup also writes `Dolphin.ini` and `GFX.ini` to `%APPDATA%\Dolphin Emulator\Config\` with 1080p internal resolution, a 2560x1440 window, background input, `HotkeysRequireFocus = False` for autosave, and `ConfirmStop = False` so Dolphin closes without an exit popup.
- The copied controller files work without extra setup. To change bindings later, open `Dolphin.exe` by itself (not through the Arcade) and use the Dolphin guide: <https://dolphin-emu.org/docs/guides/configuring-controllers/?nocr=true#Emulated_Wii_Remote>. Choose **Standard Controller** for GameCube games or **Emulated Wii Remote** for Wii games, then map your controller.
- Dolphin saves controller mappings in `%APPDATA%\Dolphin Emulator\Config\GCPadNew.ini` (GameCube) and `WiimoteNew.ini` (Wii Remote, Nunchuk, and Classic Controller). To copy them to another PC, close Dolphin and copy those two files (and `Dolphin.ini` and `GFX.ini`) to the same folder on the other PC. For portable Dolphin, use `User\Config\` beside `Dolphin.exe`.

## Test before uploading

Do not change your live Vodka or Larp setup first. Test on a copy with a separate data folder:

1. Copy the `Jasons-Arcade` package to a test folder, for example `D:\Jasons-Arcade-Test`.
2. Copy your game folder to a test folder, for example copy `D:\Vodka` to `D:\TEST\Vodka`. If the copy contains your old `PS2VI` folder or mod DLLs, remove them from the copy so you see a clean install. Keep your live folders untouched.
3. Open the test package and run Setup without `-Yes` so you can check every prompt and message:

   ```
   .\Setup.cmd -GameFolder "D:\TEST\Vodka" -GameType Vodka
   ```

   Setup offers `D:\TEST\Jasons Arcade` (beside the game folder) and asks `Install Jason's Arcade to this location? [Y/N]`. Answer N to pick another folder. Next Setup lists `GameCube / Wii`, `N64`, `Xbox`, and `PS2` with `[Y/N]` prompts; answer Y or N for each one you want. For Larp, use `-GameFolder "D:\TEST\Larp" -GameType Larp`; Setup offers `D:\TEST\Jasons Arcade`. Add `-KeyboardMouse -ArcadeKey F11` to test keyboard/mouse mode. To skip the questions, add `-ArcadeFolder` and `-Emulators` (or use `-Yes` to accept the defaults).
4. Use Steps 7 and 8 (answer N to add your own PS2 BIOS and Xbox files) to copy your test PS2 BIOS and Xbox files to `D:\TEST\Jasons Arcade\Emulators\...`, or press Y to let Setup download them. Use a legally owned test ROM or XISO in Step 9.
5. Start `D:\TEST\Vodka\vodka.exe` (or `D:\TEST\Larp\bin\larp.exe`) and test the Arcade, emulators, resolution, and Arcade key.
6. When finished, delete the test folders. Your live setup was not changed.

If you test on your live game folder instead, Setup saves replaced game files under `<Arcade data>\Backups\<date-time>\Game\`. You can restore them from there. To test only emulators and settings without touching the game folder, add `-SkipMods`.

## Re-run Setup after moving or updating

Run `Setup.cmd` again if you:

- update or reinstall Vodka or Larp (a game update may remove mod files from the game folder),
- move the game folder, the Jason's Arcade folder, or the setup folder,
- add a BIOS/HDD file,
- want to change controller/keyboard mode or the Arcade key,
- refresh the emulator patches, arcade, autosave code, and Dolphin settings.

Setup reuses emulators that are already installed, keeps `ROMS\`, `Covers\`, and existing emulator settings where it can, updates paths, and reapplies the bundled TV builds and source patches on every run.

Setup can also be run with options. In PowerShell, use `-ExecutionPolicy Bypass` (or pass the same options to `Setup.cmd`):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install.ps1 -GameFolder "D:\Vodka" -GameType Vodka -Yes
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install.ps1 -GameFolder "D:\Larp" -GameType Larp -ArcadeFolder "D:\Jasons Arcade" -Yes
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install.ps1 -GameFolder "D:\OtherLayer" -GameType Other -GameExe "game.exe" -Yes
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install.ps1 -GameFolder "D:\Vodka" -Emulators PS2,N64 -Yes
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install.ps1 -GameFolder "D:\Vodka" -KeyboardMouse -ArcadeKey F11 -Yes
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install.ps1 -GameFolder "D:\Vodka" -ForceEmulators -ForcePython -Yes
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install.ps1 -GameFolder "D:\Vodka" -SkipMods -Yes
```

- `-GameType` is `Vodka`, `Larp`, or `Other`; Setup detects Vodka/Larp from the folder if omitted. For `Other`, use `-GameExe` with the executable name (for example `victory.exe` or `bin\game.exe`).
- `-ArcadeFolder` optionally sets a different data folder without asking. Without it, interactive Setup offers `Jasons Arcade` beside the game folder and lets you pick another location; `-Yes` accepts the default without asking.
- `-Emulators` picks which emulators to install (`PS2`, `Xbox`, `N64`, `GC`/`GameCube`/`Wii`/`Dolphin`). Without it, interactive Setup asks Y/N for each emulator, and `-Yes` installs all four.
- `-KeyboardMouse` enables keyboard/mouse mode.
- `-ArcadeKey` sets the keyboard hotkey (default `F7`; for example `F12`, `Pause`, `ScrollLock`). Do not use `F11` for the Arcade key, because `F11` switches true fullscreen. In controller mode, the X button on your controller is the normal way to start Jason's PS5.
- `-ForceEmulators` downloads and unpacks the emulators again.
- `-ForcePython` rebuilds the portable Python runtime.
- `-SkipMods` updates only the emulators/configs and does not touch the game folder.

## Uninstall

Close the game and any emulator first. Run `Uninstall.cmd` from the release folder (or `powershell -NoProfile -ExecutionPolicy Bypass -File .\Uninstall.ps1`). It asks for the game folder like Setup. Options: `-GameFolder`, `-GameType`, `-GameExe`, `-ArcadeFolder`, `-Yes`.

The uninstaller removes:

- the game folder mod files: `xinput1_4.dll`, `bbc_mods.dll`, and `mods\custom_radio.dll`,
- `PS2VI\Arcade`, `Start-Arcade.cmd`, `Start-Arcade.vbs`, `TV-App.txt`, `Arcade-Key.txt`, and the mod log files in `logs\`,
- everything in the Jason's Arcade data folder that Setup put there: emulator program files, `cache`, `runtime`, `Backups`, `Emulator Fixes`, and emulator data that is not kept below.

The uninstaller keeps:

- `ROMS\` and all games in it,
- `Covers\` and all cover art in it,
- emulator setting and controller/keyboard files (`*.ini`, `*.cfg`, `*.toml`, `*.xcc`) under `Emulators\`, such as `PCSX2.ini`, `xemu.toml`, `Project64.cfg`, `NRage.ini`, and input profiles,
- Dolphin settings in `%APPDATA%\Dolphin Emulator\Config` (not touched).

The kept files stay in place. Running Setup again reuses them, so controller and keyboard settings you made in the emulators are still there.

Example:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Uninstall.ps1 -GameFolder "D:\Vodka" -ArcadeFolder "D:\Jasons Arcade" -Yes
```

## Patched emulator builds

Each patched TV build is packed as its own ZIP beside the main Jason's Arcade release, so the main setup download stays small and Setup downloads only the patches for the emulators you selected:

- `Jasons-Arcade-Patch-PS2TV.zip` — PS2TV (full patched PCSX2 runtime and `pcsx2-tv-picture.patch`)
- `Jasons-Arcade-Patch-Dolphin.zip` — Dolphin TV `Dolphin.exe` (GameCube / Wii) and `dolphin-tv-picture.patch`
- `Jasons-Arcade-Patch-Xemu.zip` — Xemu TV `xemu.exe` with runtime DLLs (Xbox) and `xemu-tv-picture.patch`
- `Jasons-Arcade-Patch-Project64.zip` — Project64 GLideN64 TV plugin `GLideN64.dll` (Nintendo 64) and `gliden64-tv.patch`

They include the 2560x1440 direct-to-TV output, the shadow-only contrast curve (0.35) with clean highlights, and the Xemu snapshot fixes. Each ZIP holds its build files at the top level, `Patches\`, `README.txt` with manual copy steps, and `SHA256SUMS.txt`. They do not include BIOS files, ROMs, saves, or personal settings.

Setup looks for each ZIP beside `Install.ps1` (or in its parent folder) first, then downloads it from the `emulatorpatches` entry for that emulator in `sources.json` when `url` and `sha256` are set. It unpacks only the selected patches at the end of Setup and copies the source patches into `Emulator Fixes\Patches\`. The arcade, autosave code, Dolphin controller/config files, and setup configs are installed by Setup too. You only need to add your own games (and BIOS/Xbox files from hardware you own).

Package the four ZIPs from the builds on this PC:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\Package-EmulatorPatches.ps1
```

This writes the four `Jasons-Arcade-Patch-*.zip` files beside the release folder, prints each SHA-256, and prints the `sources.json` lines to fill in. Upload the four ZIPs as GitHub Release assets beside the main release ZIP; manual copy steps are inside each ZIP's `README.txt`.

## Optional: custom PS2TV build

Setup always installs official PCSX2 2.8.2 in window-capture mode. It matches the working video/pad settings and works without a custom build at 1080p, 1440p, and 4K; the Arcade runs official PCSX2 at 3x upscale and fits the picture to the game screen.

For direct in-TV output you can use the custom PS2TV build (built from PCSX2 v2.8.2 with `extras\ps2tv\pcsx2-tv-picture.patch`, like the `PS2TEST\pcsx2\bin` folder). The `Jasons-Arcade-Patch-PS2TV.zip` release asset includes the latest PS2TV build, and Setup applies it when PS2 is selected. Setup also creates portable settings for PS2TV and copies the PS2 BIOS there. In controller mode the Arcade uses PS2TV; the build outputs 2560x1440 pictures and the game scales them to fit the TV screen, like the other direct TV builds. PS2TV renders the final post-processed PCSX2 picture (aspect ratio, FXAA/ShadeBoost and selected TV shader) with a shadow-only contrast curve (0.35) with clean highlights (covers and the arcade UI are unchanged). In keyboard/mouse mode the Arcade uses official PCSX2 window capture automatically when it is available.

**Download for new players (release asset):**

1. On the PC that has the custom build, package the patches (this includes `Jasons-Arcade-Patch-PS2TV.zip`):

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\Package-EmulatorPatches.ps1
   ```

   The script prints each ZIP's SHA-256.
2. Upload `Jasons-Arcade-Patch-PS2TV.zip` as an asset on a GitHub Release for this project.
3. Put the asset URL and SHA-256 in `sources.json` under `emulatorpatches.ps2` (`url` and `sha256`). Setup then downloads and applies the build automatically when PS2 is selected.

**Use a local build now:**

Copy the **whole contents** of the custom build's `bin` folder into `Jasons Arcade\Emulators\PS2TV\` so `pcsx2-qt.exe` is directly inside `PS2TV\` with all its DLLs and resources. Do not copy only the `.exe`. Run `Setup.cmd` again; it detects `Emulators\PS2TV\pcsx2-qt.exe` and writes `kind: "tv"` in `emulators.json`. The arcade starts PS2 with `-nogui -fastboot`, and the build sends its 2560x1440 pictures through `Local\PS2VI-TV` shared memory (and `tv-live.rgba` fallback) to the TV.

To go back to official PCSX2, remove `Emulators\PS2TV` and run `Setup.cmd` again. If you configured the PS2 patch download in `sources.json`, clear `emulatorpatches.ps2.url` first.

See `extras\ps2tv\README.md` for patch details and `extras\bbc-mods\README.md` for the TV mod source patch.

## Optional: custom Dolphin TV build

GameCube and Wii games run through Dolphin. Setup downloads Dolphin 2609b and applies the patched Dolphin TV build automatically, so its picture goes directly to the TV with no window capture, like PS2TV. Patch details and build steps are in `extras\dolphin-tv\README.md`.

Setup copies the Dolphin controller files and settings automatically. To change controller bindings later, open `Dolphin.exe` by itself and use the [Dolphin controller guide](https://dolphin-emu.org/docs/guides/configuring-controllers/?nocr=true#Emulated_Wii_Remote). `Jasons-Arcade-Patch-Dolphin.zip` (beside the release) contains the `Dolphin.exe` build and its source patch.

The build renders the final post-processed Dolphin picture into 2560x1440 RGBA frames through `Local\PS2VI-TV` shared memory (with a `tv-live.rgba` fallback), with a shadow-only contrast curve (0.35) with clean highlights (covers and the arcade UI are unchanged). It keeps Dolphin's color correction, gamma, aspect ratio, and selected post-processing shader. To use it, replace `Dolphin.exe` with the patched build and set the GameCube / Wii entry in `emulators.json` to `"kind": "tv"` with `"args": ["-b", "-e", "{game}"]`. Keep the original `Dolphin.exe` to return to window capture with `"kind": "window"`.

## Optional: custom Xemu TV build

Xbox games work with the standard Xemu window-capture setup. A patched Xemu 0.8.140 build can also send its picture directly to the TV, with no window capture, like PS2TV and Dolphin TV. Patch details and build steps are in `extras\xemu-tv\README.md`. The `Jasons-Arcade-Patch-Xemu.zip` release asset includes the patched `xemu.exe`, runtime DLLs, and its source patch. Setup applies this build when Xbox is selected, and the Arcade opens Xbox in true fullscreen by default. To keep Xbox on the in-game TV picture instead, press **F11** after it starts, or set `"start_fullscreen": false` in the Xbox entry of `PS2VI\Arcade\emulators.json`.

The build reads the finished OpenGL frame and writes 2560x1440 RGBA frames through `Local\PS2VI-TV` shared memory (with a `tv-live.rgba` fallback), with a shadow-only contrast curve (0.35) with clean highlights (covers and the arcade UI are unchanged). Xemu's picture enhancements and overlay are kept. When the Arcade closes Xemu, the build saves a snapshot if `PS2VI_TV_SNAPSHOT_SAVE` is set, and loads `PS2VI_TV_SNAPSHOT_LOAD` at startup for resume. Each save uses a new snapshot name, and `PS2VI_TV_SNAPSHOT_DELETE` removes the previous snapshot. The patch also pauses the APU thread while VM state loads and skips the optional snapshot thumbnail on close, fixing snapshot-load assertions and crashes in the hidden TV window. To use it, replace `xemu.exe` with the patched OpenGL build (keep its runtime DLLs beside it if it is dynamic) and set the Xbox entry in `emulators.json` to `"kind": "tv"` with `"args": ["-dvd_path", "{game}"]`. Keep the original `xemu.exe` to return to window capture with `"kind": "window"`.

## Optional: custom Project64 TV plugin (Nintendo 64)

Nintendo 64 games work with the standard Project64 window-capture setup. A patched GLideN64 graphics plugin can also send Project64's picture directly to the TV, with no window capture, like the other TV builds. Patch details and build steps are in `extras\project64-tv\README.md`. The `Jasons-Arcade-Patch-Project64.zip` release asset includes the patched `GLideN64.dll` and its source patch.

The plugin reads the finished OpenGL frame after swap, hides the Project64 game window while TV output is active, and runs the scaling and shared-memory copy on a worker thread so emulation stays smooth. It writes 2560x1440 RGBA frames through `Local\PS2VI-TV` shared memory (with a `tv-live.rgba` fallback), with a shadow-only contrast curve (0.35) with clean highlights (covers and the arcade UI are unchanged). GLideN64's graphics enhancements are kept. To use it, keep the original `GLideN64.dll` as a backup, put the patched `GLideN64.dll` in `Plugin\GFX\GLideN64\`, and set the Nintendo 64 entry in `emulators.json` to `"kind": "tv"` with `"args": ["{game}"]`. Keep the original plugin to return to window capture with `"kind": "window"`.

## Troubleshooting

- **"Close Vodka/Larp before running Setup"** — close the game (check Task Manager if needed) and run Setup again.
- **"Setup cannot write to ..."** — the game folder is read-only or protected (for example `Program Files`). Move the game to a writable folder or run Setup as administrator.
- **Nothing happens on X in the game** — check `PS2VI\TV-App.txt` points to `Start-Arcade.cmd` (for Larp it is `bin\PS2VI\TV-App.txt`), and read `PS2VI\Arcade\arcade.log`.
- **Arcade key does not work** — check `PS2VI\Arcade-Key.txt` has your key's Windows virtual-key code and `PS2VI\Arcade\settings.json` has `arcade_key_vk`; rerun Setup to rewrite both. Some games capture keyboard input; try the key while the emulator window or game is focused.
- **Arcade opens but games do not start** — check emulator paths in `emulators.json` and the BIOS/HDD files above. Rerun Setup if you moved folders.
- **PS2 game starts but TV is black** — in window-capture mode check `arcade.log` for capture errors; in PS2TV mode check the full `bin` contents and that keyboard/mouse mode has official PCSX2 installed for fallback.
- **Xbox controller does not work in Xemu** — select the controller once in Xemu's input settings, or rerun Setup in controller mode.
- **Xbox opens in full screen instead of the in-game TV picture** — this is the default. Press **F11** to switch to the TV picture, or set `"start_fullscreen": false` in the Xbox entry of `PS2VI\Arcade\emulators.json`.
- **No games shown** — game files must be directly in the matching `ROMS` subfolder with a supported extension. Xbox games must be XISO files (`.xiso` or `.xiso.iso`), not raw `.iso` dumps.
- **Wrong resolution in a game** — make sure the game's `settings.ini` has `[picture] resolution = WxH` or set `GAME_RESOLUTION`/`LARP_RESOLUTION`/`VODKA_RESOLUTION` (for example `2560x1440`), then start the game again from the Arcade. Check `arcade.log` for the detected resolution and updater messages.
- **Protocol/SSL error in Setup** — use Windows PowerShell 5.1 or newer, and check the PC clock and internet connection. Download URLs and hashes are in `sources.json`.

## Legal and credits

This project ships no games, BIOS files, or Xbox hard-drive images. Setup downloads official emulator releases and applies the patched emulator builds from the separate `Jasons-Arcade-Patch-*.zip` files plus their source patches. Use only files you own.

- **bbc-mods** — TV mod and Custom Radio; GNU GPL v3 or later. Source patch and current DLL hash: `extras\bbc-mods\README.md`. License: `LICENSE-GPL-3.0.txt` and `extras\bbc-mods\LICENSE-bbc-mods.txt`.
- **PCSX2** — GPL-3.0-or-later; <https://pcsx2.net/>. Optional TV patch: `extras\ps2tv\pcsx2-tv-picture.patch`.
- **Project64** — <https://www.pj64-emu.com/>. Optional TV plugin patch: `extras\project64-tv\gliden64-tv.patch`.
- **GLideN64** — GPL-2.0; <https://github.com/gonetz/GLideN64>. Optional TV plugin patch: `extras\project64-tv\gliden64-tv.patch`.
- **Xemu** — GPL-2.0; <https://xemu.app/>. Optional TV patch: `extras\xemu-tv\xemu-tv-picture.patch`.
- **Dolphin** — GPL-2.0-or-later; <https://dolphin-emu.org/>. Optional TV patch: `extras\dolphin-tv\dolphin-tv-picture.patch`.
- **Python packages** — NumPy, Pillow, OpenCV, windows-capture (installed from PyPI into the portable runtime when needed).

See `CREDITS.md` for details.
