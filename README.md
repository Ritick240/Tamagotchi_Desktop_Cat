# Byte — a desktop pet for Windows

Byte lives on your Windows desktop. He walks along the taskbar, lands on and rides window title
bars, has Tamagotchi needs, and reacts live to your Claude Code sessions: he thinks while Claude
works, waves when Claude needs you, celebrates when it's done, and gets sleepy near usage limits.

Windows 10 or 11. No telemetry, and no network access other than 127.0.0.1, except
[Pet chat](#pet-chat), which is off unless you turn it on.

**Two characters.** Pick who lives on your desktop in Settings → **Character** (or tray → Character): **Miso**, an
orange tabby cat (the default; Byte comes to visit), or **Byte**, the little robot (Pixie the cat
comes to visit). Both have every animation; switching keeps the pet's needs, age and stage. This
README says "Byte" throughout, but it all applies to Miso too.

## Install

1. Get the `ByteBuddy` folder: build it (see [Build the exe](#build-the-exe)) or copy a build you
   were given. It contains `ByteBuddy.exe` and an `_internal` folder; keep them together.
2. Put the folder somewhere permanent, for example `%LOCALAPPDATA%\Programs\ByteBuddy`. Claude
   Code's status line points at the exe, so moving it later means redoing step 5 of
   [Claude Code setup](#set-it-up).
3. Run `ByteBuddy.exe`. If Windows shows **"Windows protected your PC"**, see
   [SmartScreen](#windows-protected-your-pc-smartscreen).
4. Byte appears on your taskbar, and his icon appears in the tray (it may be in the **^**
   overflow; drag it onto the taskbar to keep it visible).
5. Optional: right-click Byte → **Settings…** → **Start Byte when I sign in to Windows**.

Only one Byte runs at a time. Launching `ByteBuddy.exe` again just brings him back (useful if you
hid him).

**Uninstall:** turn off *Start with Windows* in Settings, choose **Quit** in the tray menu, delete
the `ByteBuddy` folder and `%APPDATA%\ByteBuddy`, and remove Byte's `hooks` entries and
`statusLine` from `~/.claude/settings.json`.

## Run from source

Requires Python 3.12+.

```powershell
py -3.14 -m venv venv
venv\Scripts\python -m pip install -r requirements.txt
venv\Scripts\python -m byte_pet
```

Most options are in **Settings…** (tray menu or right-click Byte) and are saved to
`%APPDATA%\ByteBuddy\settings.json`. Command-line flags override them for one run:
`--fps 30|60` (sprite set), `--scale 1|1.5|2`, `--speed <px/s>`, `--port <n>` (default 47770).

## Playing with Byte

- **Drag** him with the left mouse button; **fling** and let go to throw him.
- He lands on the **top edge of windows** and **rides** them when you move the window. If the window
  closes, minimizes, maximizes or gets covered, he falls.
- **Click**: a pat and a happy hop (wakes him if asleep). **Double-click**: stats panel.
- **Right-click** him (or use the tray menu): **Feed**, **Play** (he chases your cursor for a few
  seconds), **Sleep / Wake up**, **Stats…**, **Timer** (Byte dances when it finishes). The tray
  icon also has Show/Hide and Quit.
- **Bring the cursor close** and he looks at it; leave it there and he gets curious. **Whiz past
  him** (or click right next to him) and he jumps, at most once every 30 seconds.
- **Shift + right-click** him for the hidden debug menu: trigger any surprise (startled, dance,
  friend visit, coffee break, timer done, ghost / revive) or play any animation for a few seconds.

## Things Byte does on his own

| When | Byte |
|---|---|
| Now and then while idle | sits down and **reads** a little book (20–60 s), or **sips coffee** |
| You've been active for 90 minutes without a 5-minute break | **sips coffee** and asks *"Coffee break?"* (at most once per 90 min) |
| Audio has been playing for 5+ seconds (short system sounds don't count) | puts on **headphones** and bobs along; when he's happy he sometimes **dances** |
| A full-screen video is playing in a browser or media player | **watches with you**: sits small and semi-transparent in the bottom-right corner with **popcorn** instead of hiding (setting *Watch with me*). Games and other full-screen apps still hide him. |
| No input from you and no Claude Code activity for 2 minutes | gets **bored** (yawns), until his 5-minute nap |
| Still bored a few seconds later (at most every 30 minutes) | stands up and **scratches** the screen, then walks off pleased. The claw marks stay where he scratched (20 s by default), then fade out over 3 s. They're click-through, and at most 3 are on screen (both adjustable in Settings → Scratch marks; turn off with Behaviours → Scratching) |
| About once a day, while you're around | a little **dance** |
| Once or twice a day | his friend (**Byte** visits Miso, **Pixie** visits Byte) walks in from the nearest screen edge, they wave at each other for a few seconds, and the friend walks out the other way. The pet is happier afterwards. |

Each one can be turned off in **Settings → Behaviours**. Audio detection reads only the output
level meter of your default speakers (Windows Core Audio, via `pycaw`); nothing is recorded.

**Pet can die** (off by default): if food and happiness both stay at 0 for a whole day, Byte becomes
a ghost that only floats around, hovering a little above the ground. A ghost can't be
picked up or clicked, doesn't eat, hop or talk, and doesn't react to Claude Code or anything
else. **Revive Byte** in the tray or right-click menu
brings him back hungry and a bit down (hunger 30, happiness 35) but rested (energy 60). With the setting off, a neglected Byte just stays sad. (Energy
never stays at 0, because he collapses asleep and recovers, so "all needs at 0" means food and
happiness.)

## Needs

| Need | Drops (awake) | Low means |
|---|---|---|
| Food | 6 / hour | below 25: walks slower; a toast at most every 45 min |
| Happy | 4 / hour (×2 when hungry or exhausted) | above 75 he hops for joy more often |
| Energy | 5 / hour; asleep **+20 / hour** | below 25: `tired`; at 5 he falls asleep on his own |

While the app is closed Byte is treated as sleeping: at most 12 h are simulated, and time away never
pushes food or happiness below 20. He grows **baby → teen** (1 day old, care ≥ 40%) → **adult**
(4 days, care ≥ 55%); care is his average wellbeing over time.

**Sad.** Byte gets sad (droopy face, a tear, a little rain cloud) when happiness drops below 30,
or when the app has been running for 2 hours without you feeding, playing with or clicking him.
While sad he mopes instead of idling, walks less and slower, and doesn't hop for joy. **Feeding or
playing cheers him up** (happiness rises to at least 35) with a happy hop; a click clears the
loneliness part.

State lives in `%APPDATA%\ByteBuddy\state.json`, saved every minute and on exit (atomic writes).
Set `BYTEBUDDY_HOME` to use another folder (handy for testing).

## Byte notices your computer

| What happens | What Byte does |
|---|---|
| No keyboard or mouse input for 5 minutes | naps (and recovers energy) |
| You come back | wakes up and hops hello; if you put him to bed yourself, he stays asleep |
| CPU above 85% for 30 seconds | gets sweaty and `tired` until it stays below 70% for 10 s |
| On battery, below 15% | `tired` |
| Night (23:00–06:00) | sleepier: tired below 40 energy (not 25), walks slower, idles longer |
| You type steadily (3+ keys/s for about 2 s) | puts on his glasses and types along, tapping at your pace (0.7×–1.5×); stops about 3 s after you do |
| A full-screen app is in front (game, video, slides) | hides, and do-not-disturb turns on until it's gone |

Claude Code still wins: a session waiting for you wakes him from a nap.

**Typing mimic and privacy.** Byte only counts key-down timestamps. He never records, logs or
stores which keys you press. To ignore auto-repeat he remembers which keys are *currently held*,
in memory only, until you let go. Detection uses Windows Raw Input, which gets a copy of keyboard
input rather than sitting in its path, so Byte can never make your typing lag. Typing in apps
running as administrator isn't seen. Turn it off in **Settings → Typing mimic**.

## Do not disturb

Toggle **Do not disturb** in the tray or right-click menu, or set a daily schedule in Settings.
While it's on: no toasts, no sounds, and Byte doesn't walk to your Claude Code windows (he still
waves where he is, and the speech bubble still shows). It turns on by itself while a full-screen
app is in front; the menu shows why (for example "full-screen app" or "scheduled until 08:00").

## Settings

Character (Miso or Byte), frame rate (30/60), size (1×, 1.5×, 2×), walk speed, sounds, do-not-disturb schedule, typing
mimic, **Behaviours** (coffee breaks, reading, music, watch with me, curious, startled, bored, scratching,
friend visits, pet can die), scratch marks (how long they stay, how many at once),
pet chat, Claude Code port, start with Windows, and **Reset pet…**. Everything applies immediately when you press OK.

- **Sounds** are short blips (click, eating, Claude needs you, Claude finished, welcome back).
  They're off by default. `tools/make_sounds.py` generates them into `assets/sounds/`.
- **Changing the port** moves Byte's event server at once. The hook scripts read
  `%APPDATA%\ByteBuddy\port`, so Claude Code follows without editing anything. If the new port is
  taken, Byte keeps the old one and tells you.
- **Start with Windows** adds a `ByteBuddy` value under
  `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` pointing at `ByteBuddy.exe` (from
  source: the venv's `pythonw.exe` with `run_byte.pyw`). If you move Byte, toggle it off and on.

## Pet chat

Send short messages (up to 140 characters) to a friend who also runs ByteBuddy. Your message
pops up in a speech bubble over their pet, and theirs over yours.

1. Settings → tick **Pet chat**, enter **Your name**, press **New code**, then **Copy**, and OK.
2. Send the code to your friend privately (a chat app, in person). They paste the **same code**
   in their Settings and turn Pet chat on.
3. Right-click your pet → **Send message…**. The pet says "Sent ✓". On their side the pet hops,
   waves and shows `YourName: message` for 12 seconds. If their pet is hidden (or a ghost) they
   get a Windows toast instead.

How it works and what leaves your PC:
- Messages go through **ntfy.sh**, a free public relay; no account or server of your own, no port
  forwarding. Each pet keeps one HTTPS connection to it while chat is on.
- Everything is **end-to-end encrypted** (AES-256-GCM, key derived from the code with scrypt).
  The relay topic is derived from the code too. ntfy.sh only sees scrambled text, your IP
  address, the topic name and when messages are sent. Anyone without the code can't read or
  forge messages. Old (over 10 minutes) and replayed messages are ignored.
- The code is stored in `%APPDATA%\ByteBuddy\settings.json` and is never logged; message text is
  never logged either. Treat the code like a password: anyone who has it can read and send.
  Press **New code** (and share it again) to change it.
- Pet chat is for two (or a few) friends sharing one code; everyone with the code sees every
  message.

## Claude Code integration

Byte listens on **127.0.0.1:47770** (localhost only) for events from small scripts that Claude Code
runs. Every request must carry a random token that Byte creates on first run in
`%APPDATA%\ByteBuddy\token`. The scripts read it from there. Nothing leaves your machine, and
Byte never logs your prompts or Claude's messages.

### Set it up

1. Start Byte.
2. Open the tray menu → **Set up Claude Code integration…** Its first line should say
   *"Byte is listening for Claude Code on 127.0.0.1:47770."*
3. Choose the hook shell:
   - **Git Bash (recommended).** Claude Code runs hook commands through Git Bash on Windows when
     it is installed, so this uses `byte_hook.sh` (curl).
   - **PowerShell**, only if you don't have Git Bash. This uses `byte_hook.ps1`.
4. Click **Copy to clipboard**.
5. Open `%USERPROFILE%\.claude\settings.json` in an editor and merge the JSON in. Byte never edits
   that file for you.
   - If the file doesn't exist, paste the snippet as the whole file.
   - If it already has a `"hooks"` object, add Byte's events into it. If an event is already
     there, add Byte's `{ "hooks": [ ... ] }` entry to that event's array.
   - If you already have a `statusLine`, the dialog notices and builds a command that chains it
     (see below), so replace yours with the dialog's.
6. Restart Claude Code (or run `/hooks` to reload). Send a prompt: Byte starts `thinking`.

**Upgrading from an earlier Byte?** The snippet gained a `PreToolUse` entry (matcher
`Read|Grep|Glob`) so Byte can show `reading`. Copy the snippet again and add that entry; the
others are unchanged.

The dialog copies the scripts to `%APPDATA%\ByteBuddy\integrations\` so the paths in your settings
stay valid. The snippet looks like this:

```json
{
  "hooks": {
    "UserPromptSubmit": [{ "hooks": [{ "type": "command", "async": true, "timeout": 5,
      "command": "bash \"C:/Users/<you>/AppData/Roaming/ByteBuddy/integrations/byte_hook.sh\"" }] }],
    "PreToolUse": [{ "matcher": "Read|Grep|Glob", "hooks": [{ "...": "same entry" }] }],
    "...": "same entry for SessionStart, Notification, PostToolUse, Stop, SessionEnd"
  },
  "statusLine": { "type": "command", "padding": 0,
    "command": "\"C:/Users/<you>/AppData/Local/Programs/ByteBuddy/ByteBuddy.exe\" --statusline" }
}
```

How the scripts behave:
- **The hook scripts never block Claude Code.** They run in the background (`async`), time out
  after 1 s, print nothing, and always exit 0, even when Byte isn't running.
- **The status line still shows something useful** (for example `Opus · ctx 31% · 5h 24%`) and
  forwards the status JSON to Byte, which is how Byte learns your usage limits.
  `ByteBuddy.exe --statusline` does this without loading any of the pet (about 0.2 s, no Python
  needed). From source the dialog uses `python byte_statusline.py` instead.
- **Already have a status line?** The dialog notices it and chains it for you:
  `--statusline --chain '<your command>'` runs your command (through Git Bash) with the same
  input and prints its output, so the only change is that Byte gets a copy.

### What Byte does

| Claude Code | Byte |
|---|---|
| `SessionStart` | wakes up, small hop |
| `SessionStart` · `source` `compact` (after `/compact` or auto-compaction) | clears the context gauge (no hello hop) |
| `UserPromptSubmit` | `thinking` |
| `PreToolUse` · `Read`, `Grep`, `Glob` (matcher `Read\|Grep\|Glob`) | `reading` until the next event or about 4 s |
| `Notification` · `permission_prompt` (also `elicitation_dialog`, `agent_needs_input`) | waves, red bubble *"Claude needs your approval!"*, toast |
| `Notification` · `idle_prompt` | waves, bubble *"Your turn!"* |
| `PostToolUse` | back to `thinking` (e.g. after you approved); doesn't cut `reading` short |
| `Stop` | `celebrate` for ~2 s |
| `SessionEnd` | forgets the session |
| status line: `context_window.used_percentage` ≥ 85% | `context_full` (puffed up, red gauge) whenever that session is idle, until you `/compact` |
| 5-hour usage ≥ 75% | `tired` |
| 5-hour usage ≥ 95% | `sleep`, bubble *"Zzz… back at HH:MM"* |
| weekly usage ≥ 90% | a worried bubble every 30 min |

When a session is waiting, the following applies:
- **He walks to its window.** Byte looks for the terminal or editor window whose title contains
  the session's folder name, then walks over to it and waves.
- **Clicking Byte brings that window to the front.**
- **Waiting longer escalates.** After 2 minutes he bounces. After 5 minutes you get one more toast.
- **Several sessions waiting** shows a badge with the count.
- **No nagging while you're using it.** If that window is in front and you used it in the last
  10 seconds, Byte stays quiet.

## Logs

`%APPDATA%\ByteBuddy\logs\byte.log` (rotated at 1 MB, 5 old files kept). Errors inside Byte are
logged with a traceback and he keeps running; a native crash goes to `faults.log` in the same
folder. The log never contains your prompts or Claude's messages.

## Build the exe

```powershell
venv\Scripts\python -m pip install -r requirements.txt
venv\Scripts\pyinstaller ByteBuddy.spec --noconfirm
```

The result is `dist\ByteBuddy\` (about 65 MB): `ByteBuddy.exe` plus `_internal\`. It's a
one-folder build on purpose. A one-file exe unpacks all of Qt on every start, and Claude Code
runs the status line after every response. The spec leaves out Qt parts Byte never loads.

The exe carries Windows version info (Properties → Details; Task Manager lists it as *Byte
desktop pet*). The version comes from `__version__` in `byte_pet/__init__.py`; bump it there.
Quit Byte before rebuilding: PyInstaller can't replace a running `dist\ByteBuddy`.

## Tests

```powershell
venv\Scripts\python -m pytest
```

The integration tests run the real `byte_hook.sh` (Git Bash), `byte_hook.ps1` (Windows PowerShell
and PowerShell 7) and `byte_statusline.py` against a live event server.

## Layout

- `byte_pet/`: the app.
  - Pure and unit-tested: `needs.py`, `brain.py`, `physics.py`, `claude_state.py`,
    `awareness.py`, `cursor_sense.py`, `settings.py`.
  - Qt and Win32: `sprite.py`, `world.py`, `pet_window.py`, `pet.py`, `claude_bridge.py`,
    `events_server.py`, `claude_setup.py`, `system_watch.py`, `typing_watch.py`, `audio.py`,
    `surprises.py`, `friend_window.py` (the visiting friend), `pet_chat.py`, `scratch_marks.py`,
    `settings_dialog.py`, `autostart.py`,
    `sounds.py`, `bubble.py`, `stats_panel.py`, `tray.py`, `notify.py`, `main.py`.
  - Process plumbing: `cli.py` (entry; `--statusline`), `logs.py`, `single_instance.py`, `paths.py`.
- `run_byte.pyw`: starts Byte without a console window (Start with Windows from source, and the
  PyInstaller entry script). `ByteBuddy.spec`: the PyInstaller build.
- `integrations/`: `byte_hook.sh`, `byte_hook.ps1`, `byte_statusline.py`.
- `assets/sprites/<character>/{30,60}fps/` (`byte`, `miso`): animation strips and `sheet.json`. `assets/icons/byte.ico` is
  generated by `tools/make_icon.py`. `assets/sounds/*.wav` are generated by `tools/make_sounds.py`.
- `tools/make_sprites.py`: the generator the sprites came from (all 26 animations, including
  the friend's `friend_walk` / `friend_wave` and the directional `look`); `--cat` makes Miso.

## Troubleshooting

### "Windows protected your PC" (SmartScreen)

`ByteBuddy.exe` isn't code-signed, so Windows warns about it when it came from the internet (a
download, a chat attachment, a zip from someone else). A build you made yourself isn't flagged.

- Click **More info → Run anyway**. Windows remembers the choice for that file.
- Or, before extracting a zip: right-click it → **Properties** → tick **Unblock** → **OK**. In
  PowerShell: `Get-ChildItem -Recurse <folder> | Unblock-File`.
- Only do this for a build you trust; you can always build it yourself from this repository.

### Port already in use

The tray toast says *"Byte can't hear Claude Code"* and the setup dialog says the port is
unavailable. Something else (or a second copy of Byte with another `BYTEBUDDY_HOME`) holds 47770.

1. See who: `netstat -ano | findstr :47770`, then look the PID up in Task Manager.
2. Or just pick another port: **Settings… → Claude Code port**. Byte moves at once and writes it to
   `%APPDATA%\ByteBuddy\port`; the hook scripts and the status line read that file, so you don't
   need to change `settings.json`.

### Hooks not firing (Byte doesn't react to Claude Code)

Work through these in order:

1. **Is Byte listening?** The setup dialog's first line says so, or run
   `curl http://127.0.0.1:47770/health` (use your port), which should print
   `{"ok": true, "app": "ByteBuddy"}`.
2. **Are the hooks loaded?** Run `/hooks` in Claude Code; Byte's command should be listed under
   `SessionStart`, `UserPromptSubmit`, `PreToolUse` (Read|Grep|Glob), `Notification`,
   `PostToolUse`, `Stop` and `SessionEnd`. If
   not, check that `~/.claude/settings.json` is valid JSON (a missing comma silently disables it)
   and restart Claude Code.
3. **Does the script reach Byte?** Run it by hand in Git Bash:
   ```bash
   echo '{"hook_event_name":"Stop","session_id":"test"}' | bash "$APPDATA/ByteBuddy/integrations/byte_hook.sh"
   ```
   Byte should celebrate. If not, check that `%APPDATA%\ByteBuddy\token` exists (Byte creates it on
   first start).
4. **Look at the log**: `%APPDATA%\ByteBuddy\logs\byte.log` shows `claude: ...` lines for events
   Byte acted on, and any errors.
5. **Is the status line ours?** Usage limits (`tired`/`sleep`) only arrive through the status line.
   Claude Code includes `rate_limits` only for Claude.ai subscriptions, and only after the first
   response of a session.

### Git Bash missing

Claude Code on Windows runs hook commands through Git Bash when it's installed (Git for Windows,
or the path in the `CLAUDE_CODE_GIT_BASH_PATH` environment variable), and PowerShell otherwise.

- Without Git Bash, choose **PowerShell** in the setup dialog. It uses `byte_hook.ps1` and works
  with Windows PowerShell 5.1 and PowerShell 7.
- A chained status line (`--chain`) runs your old command through Git Bash; without it the command
  runs through `cmd.exe`, so a bash-only command (like `~/.claude/statusline.sh`) won't work.
- Installing Git for Windows later? Re-open the setup dialog and switch to Git Bash (it's faster).

### Other

- **Byte vanished.** A full-screen app is probably in front; he comes back when it closes. Or you
  hid him: click the tray icon, or launch `ByteBuddy.exe` again.
- **No toasts.** Check whether Do not disturb is on (the tray tooltip says so), and that
  notifications for Byte aren't turned off in Windows Settings → System → Notifications.
- **Status line stopped working after moving Byte.** The `statusLine` command contains the exe's
  path. Re-open the setup dialog and copy the new command into `settings.json`.
- **Something else is wrong.** Attach `%APPDATA%\ByteBuddy\logs\byte.log` to your report.
