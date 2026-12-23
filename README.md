# ByteBuddy — Miso, a desktop pet for Windows

Miso, an orange tabby cat, lives on your Windows desktop. Miso walks along the taskbar, lands on and
rides window title bars, has Tamagotchi needs, notices what your computer is doing, and now and
then gets a visit from a little robot friend called Byte.

Windows 10 or 11. No telemetry and no network access, except [Pet chat](#pet-chat), which is off
unless you turn it on.

## Features

- **A real desktop pet.** Walks the taskbar, lands on and rides window title bars, falls when the
  window goes away. Drag it, throw it, pat it.
- **Tamagotchi needs.** Food, happiness and energy, growing up from baby to teen to adult, sad
  moods when neglected, and (optional) a ghost mode you can revive.
- **[Pet chat](#pet-chat).** Send short, end-to-end encrypted messages — or wave / heart / dance
  reactions — to a friend's pet; they pop up (or are acted out) over it, and you can see how many
  pets are on the code.
- **Scratching.** A bored Miso claws at your screen and leaves marks that fade away.
- **Toys.** Play ▸ Laser pointer sends a red dot across your screen for Miso to stalk and pounce
  on; Play ▸ Yarn ball drops a ball you can throw around for Miso to chase, swat and bat about.
- **Minigame.** Play ▸ Treat catch — a quick 30-second round where treats fall and you click them
  before they land; the more you catch, the happier Miso gets.
- **Notices your computer.** Types along when you type, puts on headphones (and sometimes
  dances) while music plays or a music app like Spotify is open, watches
  full-screen videos with you (with popcorn), naps when you're away, gets sweaty when the CPU is
  busy, suggests a coffee break, hides for games, and comments on the app you switch to — an
  editor, browser, terminal, art tool, writing app or chat.
- **Little surprises.** Reading, coffee, dances, startled jumps, and visits from Byte the robot.
- **Respects your focus.** Do not disturb (by hand, on a schedule, or automatic for full-screen
  apps), sounds off by default, and every behaviour can be turned off.
- **Private.** Typing detection counts key presses only, never which keys. Nothing leaves your PC
  unless you turn on Pet chat.

## Install

1. Get the `ByteBuddy` folder: build it (see [Build the exe](#build-the-exe)) or copy a build you
   were given. It contains `ByteBuddy.exe` and an `_internal` folder; keep them together.
2. Put the folder somewhere permanent, for example `%LOCALAPPDATA%\Programs\ByteBuddy`.
3. Run `ByteBuddy.exe`. If Windows shows **"Windows protected your PC"**, see
   [SmartScreen](#windows-protected-your-pc-smartscreen).
4. Miso appears on your taskbar, and the tray icon appears (it may be in the **^** overflow; drag
   it onto the taskbar to keep it visible).
5. Optional: right-click Miso → **Settings…** → **Start Miso when I sign in to Windows**.

Only one pet runs at a time. Launching `ByteBuddy.exe` again just brings Miso back (useful if you
hid the pet).

**Uninstall:** turn off *Start with Windows* in Settings, choose **Quit** in the tray menu, then
delete the `ByteBuddy` folder and `%APPDATA%\ByteBuddy`.

## Run from source

Requires Python 3.12+.

```powershell
py -3.14 -m venv venv
venv\Scripts\python -m pip install -r requirements.txt
venv\Scripts\python -m byte_pet
```

Most options are in **Settings…** (tray menu or right-click Miso) and are saved to
`%APPDATA%\ByteBuddy\settings.json`. Command-line flags override them for one run:
`--fps 30|60` (sprite set), `--scale 1|1.5|2`, `--speed <px/s>`.

## Playing with Miso

- **Drag** with the left mouse button; **fling** and let go to throw.
- Miso lands on the **top edge of windows** and **rides** them when you move the window. If the
  window closes, minimizes, maximizes or gets covered, Miso falls.
- **Click**: a pat and a happy hop (wakes Miso up if asleep). **Double-click**: stats panel.
- **Right-click** (or use the tray menu): **Feed**, **Play ▸** (**Laser pointer**, **Yarn ball**,
  **Treat catch 🐟** or **Chase cursor**), **Sleep / Wake up**, **Stats…**, **Timer** (a dance when it finishes),
  and — with [Pet chat](#pet-chat) on — **Send message…**, **Poke 👋** and **Send a reaction ▸**
  (wave / heart / dance). The tray icon also has
  Show/Hide and Quit.
- **Play ▸ Laser pointer**: a red dot follows your mouse (clicking still works everywhere) and
  Miso stalks, chases and pounces on it. It can never quite be caught — but every so often Miso
  lands one, a little heart pops, and happiness goes up. Pouncing tires Miso; the game ends after
  a minute, when Miso gets too tired, or via **Play ▸ Put the laser away**.
- **Play ▸ Yarn ball**: drops a yarn ball you can grab and throw — it falls, bounces and rolls
  along the taskbar and window tops. Miso runs over and swats it, knocking it away to chase again,
  and now and then hugs it for a happy moment. The ball leaves when Miso tires out, after a couple
  of minutes untouched, or via **Play ▸ Put the yarn away**.
- **Bring the cursor close** and Miso looks at it; leave it there and Miso gets curious. **Whiz
  past** (or click right next to Miso) for a startled jump, at most once every 30 seconds.
- **Shift + right-click** for the hidden debug menu: trigger any surprise (startled, dance, friend
  visit, coffee break, timer done, scratch, ghost / revive) or play any animation for a few seconds.

## Things Miso does on its own

| When | Miso |
|---|---|
| Now and then while idle | sits down and **reads** a little book (20–60 s), or **sips coffee** |
| You've been active for 90 minutes without a 5-minute break | **sips coffee** and asks *"Coffee break?"* (at most once per 90 min) |
| Audio has been playing for 5+ seconds (short system sounds don't count) | puts on **headphones** and bobs along; when happy, sometimes **dances** |
| A full-screen video is playing in a browser or media player | **watches with you**: sits small and semi-transparent in the bottom-right corner with **popcorn** instead of hiding (setting *Watch with me*). Games and other full-screen apps still hide the pet. |
| No input from you for 2 minutes | gets **bored** (yawns), until the 5-minute nap |
| Still bored a few seconds later (at most every 30 minutes) | stands up and **scratches** the screen, then walks off pleased. The claw marks stay where Miso scratched (20 s by default), then fade out over 3 s. They're click-through, and at most 3 are on screen (both adjustable in Settings → Scratch marks; turn off with Behaviours → Scratching) |
| About once a day, while you're around | a little **dance** |
| Once or twice a day | Miso's friend **Byte**, a little robot, walks in from the nearest screen edge, they wave at each other for a few seconds, and Byte walks out the other way. Miso is happier afterwards. |

Each one can be turned off in **Settings → Behaviours**. Audio detection reads only the output
level meter of your default speakers (Windows Core Audio, via `pycaw`); nothing is recorded.

**Pet can die** (off by default): if food and happiness both stay at 0 for a whole day, Miso
becomes a ghost that only floats around, hovering a little above the ground. A ghost can't be
picked up or clicked, doesn't eat, hop or talk, and doesn't react to anything. **Revive Miso** in
the tray or right-click menu brings the pet back hungry and a bit down (hunger 30, happiness 35)
but rested (energy 60). With the setting off, a neglected Miso just stays sad. (Energy never stays
at 0, because the pet collapses asleep and recovers, so "all needs at 0" means food and happiness.)

## Needs

| Need | Drops (awake) | Low means |
|---|---|---|
| Food | 6 / hour | below 25: walks slower; a toast at most every 45 min |
| Happy | 4 / hour (×2 when hungry or exhausted) | above 75: hops for joy more often |
| Energy | 5 / hour; asleep **+20 / hour** | below 25: `tired`; at 5 falls asleep on its own |

While the app is closed Miso is treated as sleeping: at most 12 h are simulated, and time away
never pushes food or happiness below 20. Miso grows **baby → teen** (1 day old, care ≥ 40%) →
**adult** (4 days, care ≥ 55%); care is the average wellbeing over time.

**Sad.** Miso gets sad (droopy face, a tear, a little rain cloud) when happiness drops below 30,
or when the app has been running for 2 hours without you feeding, playing with or clicking the pet.
While sad, Miso mopes instead of idling, walks less and slower, and doesn't hop for joy. **Feeding
or playing cheers Miso up** (happiness rises to at least 35) with a happy hop; a click clears the
loneliness part.

State lives in `%APPDATA%\ByteBuddy\state.json`, saved every minute and on exit (atomic writes).
Set `BYTEBUDDY_HOME` to use another folder (handy for testing).

## Miso notices your computer

| What happens | What Miso does |
|---|---|
| No keyboard or mouse input for 5 minutes | naps (and recovers energy) |
| You come back | wakes up and hops hello; if you put Miso to bed yourself, Miso stays asleep |
| CPU above 85% for 30 seconds | gets sweaty and `tired` until it stays below 70% for 10 s |
| On battery, below 15% | `tired` |
| Night (23:00–06:00) | sleepier: tired below 40 energy (not 25), walks slower, idles longer |
| You type steadily (3+ keys/s for about 2 s) | puts on glasses and types along, tapping at your pace (0.7×–1.5×); stops about 3 s after you do |
| A full-screen app is in front (game, video, slides) | hides, and do-not-disturb turns on until it's gone |

**Typing mimic and privacy.** Only key-down timestamps are counted. Which keys you press is never
recorded, logged or stored. To ignore auto-repeat the app remembers which keys are *currently
held*, in memory only, until you let go. Detection uses Windows Raw Input, which gets a copy of
keyboard input rather than sitting in its path, so it can never make your typing lag. Typing in
apps running as administrator isn't seen. Turn it off in **Settings → Typing mimic**.

## Do not disturb

Toggle **Do not disturb** in the tray or right-click menu, or set a daily schedule in Settings.
While it's on: no toasts and no sounds (the speech bubble still shows). It turns on by itself
while a full-screen app is in front; the menu shows why (for example "full-screen app" or
"scheduled until 08:00").

## Settings

Frame rate (30/60), size (1×, 1.5×, 2×), walk speed, sounds, do-not-disturb schedule, typing
mimic, **Behaviours** (coffee breaks, reading, music, watch with me, curious, startled, bored,
scratching, friend visits, pet can die), scratch marks (how long they stay, how many at once),
pet chat (name, code, poke message), start with Windows, and **Reset pet…**. Everything applies
immediately when you press OK.

- **Sounds** are short blips (click, eating, timer done, welcome back). They're off by default.
  `tools/make_sounds.py` generates them into `assets/sounds/`.
- **Start with Windows** adds a `ByteBuddy` value under
  `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` pointing at `ByteBuddy.exe` (from
  source: the venv's `pythonw.exe` with `run_byte.pyw`). If you move the folder, toggle it off
  and on.

## Pet chat

Send short messages (up to 140 characters) to a friend who also runs ByteBuddy. Your message
pops up in a speech bubble over their pet, and theirs over yours.

1. Settings → tick **Pet chat**, enter **Your name**, press **New code**, then **Copy**, and OK.
2. Send the code to your friend privately (a chat app, in person). They paste the **same code**
   in their Settings and turn Pet chat on.
3. Right-click your pet → **Send message…**. The pet says "Sent ✓". On their side the pet hops,
   waves and shows `YourName: message` for 12 seconds. If their pet is hidden (or a ghost) they
   get a Windows toast instead.

**Poke 👋.** Right-click → **Poke 👋** sends a one-click greeting (no typing) — their pet hops and
waves, same as a message. Set what it says in Settings → **Poke message** (defaults to "👋 Hi!").

**Reactions.** Right-click → **Send a reaction ▸** sends a wordless **Wave 👋**, **Heart ❤️** or
**Dance 🎵**, and the friend's pet acts it out: it waves, pops hearts, or breaks into a dance.
Reactions are end-to-end encrypted over the same channel as messages.

**How many are on the code.** When two or more pets share a code they form one group. The
right-click menu shows the count — `Send message… (3 on this code)` — and the Send message window
says how many are on the code right now (including you). A pet that joins is counted right away;
one that leaves (or quits) drops off within a couple of minutes. It counts only pets that are
running with Pet chat on; messages reach whoever is connected at the time.

How it works and what leaves your PC:
- Messages (and the small "I'm here" announcements behind the count) go through **ntfy.sh**, a
  free public relay; no account or server of your own, no port forwarding. Each pet keeps one
  HTTPS connection to it while chat is on.
- Everything is **end-to-end encrypted** (AES-256-GCM, key derived from the code with scrypt).
  The relay topic is derived from the code too. ntfy.sh only sees scrambled text, your IP
  address, the topic name, and the sizes and times of what's sent. Anyone without the code can't
  read or forge messages, or tell how many pets are on it. Old (over 10 minutes) and replayed
  messages are ignored.
- The code is stored in `%APPDATA%\ByteBuddy\settings.json` and is never logged; message text is
  never logged either. A random id in `chat_id` (same folder) lets your pet recognise its own
  messages, even after a restart; delete it any time and a new one is made. Treat the code like a password: anyone who has it can read and send.
  Press **New code** (and share it again) to change it.
- Everyone who shares a code is in one group: each message goes to all of them.

## Your data

Everything lives in `%APPDATA%\ByteBuddy` (or the folder in `BYTEBUDDY_HOME`):

| File | What it is |
|---|---|
| `settings.json` | your settings (including the Pet chat code) |
| `state.json` | Miso's needs, age and stage |
| `chat_id` | a random id for Pet chat (made on first start) |
| `logs\` | log files (below) |

Delete the folder to start completely fresh; to just get a new pet, use **Settings → Reset pet…**.

## Logs

`%APPDATA%\ByteBuddy\logs\byte.log` (rotated at 1 MB, 5 old files kept). Errors are logged with a
traceback and the pet keeps running; a native crash goes to `faults.log` in the same folder.

## Build the exe

```powershell
venv\Scripts\python -m pip install -r requirements-dev.txt
venv\Scripts\pyinstaller ByteBuddy.spec --noconfirm
```

The result is `dist\ByteBuddy\`: `ByteBuddy.exe` plus `_internal\`. It's a one-folder build on
purpose, because a one-file exe unpacks all of Qt on every start. The spec leaves out Qt parts the
pet never loads.

The exe carries Windows version info (Properties → Details). The version comes from
`__version__` in `byte_pet/__init__.py`; bump it there. Quit the pet before rebuilding:
PyInstaller can't replace a running `dist\ByteBuddy`.

## Tests

```powershell
venv\Scripts\python -m pip install -r requirements-dev.txt
venv\Scripts\python -m pytest
```

## Layout

- `byte_pet/`: the app.
  - Pure and unit-tested: `needs.py`, `brain.py`, `physics.py`, `awareness.py`,
    `cursor_sense.py`, `settings.py`.
  - Qt and Win32: `sprite.py`, `world.py`, `pet_window.py`, `pet.py`, `system_watch.py`,
    `typing_watch.py`, `audio.py`, `surprises.py`, `friend_window.py` (Byte's visits),
    `pet_chat.py`, `scratch_marks.py`, `speech.py`, `bubble.py`, `settings_dialog.py`,
    `autostart.py`, `sounds.py`, `stats_panel.py`, `tray.py`, `notify.py`, `main.py`.
  - Process plumbing: `cli.py` (entry), `logs.py`, `single_instance.py`, `paths.py`.
- `run_byte.pyw`: starts the pet without a console window (Start with Windows from source, and
  the PyInstaller entry script). `ByteBuddy.spec`: the PyInstaller build.
- `assets/sprites/miso/{30,60}fps/`: animation strips and `sheet.json` (Byte's visits are drawn in
  Miso's set as `friend_walk` / `friend_wave`). `assets/icons/byte.ico` is generated by
  `tools/make_icon.py`. `assets/sounds/*.wav` are generated by `tools/make_sounds.py`.
- `tools/make_sprites.py`: the generator the sprites came from (`--cat` makes Miso's set).

## Troubleshooting

### "Windows protected your PC" (SmartScreen)

`ByteBuddy.exe` isn't code-signed, so Windows warns about it when it came from the internet (a
download, a chat attachment, a zip from someone else). A build you made yourself isn't flagged.

- Click **More info → Run anyway**. Windows remembers the choice for that file.
- Or, before extracting a zip: right-click it → **Properties** → tick **Unblock** → **OK**. In
  PowerShell: `Get-ChildItem -Recurse <folder> | Unblock-File`.
- Only do this for a build you trust; you can always build it yourself from this repository.

### Other

- **Miso vanished.** A full-screen app is probably in front; Miso comes back when it closes. Or
  you hid the pet: click the tray icon, or launch `ByteBuddy.exe` again.
- **No toasts.** Check whether Do not disturb is on (the tray tooltip says so), and that
  notifications for ByteBuddy aren't turned off in Windows Settings → System → Notifications.
- **Pet chat says "Couldn't send".** Check your internet connection, and that both of you use
  exactly the same code.
- **Something else is wrong.** Attach `%APPDATA%\ByteBuddy\logs\byte.log` to your report.

## License

[MIT](LICENSE) © 2026 Ritick
