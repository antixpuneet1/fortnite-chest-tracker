# Chest Tracker

A small Windows overlay that counts Fortnite chests in a match and times how long it takes to reach 30.

It watches a tiny piece of your screen and how long you hold your interact key. Fortnite stays untouched: no memory reading, no injected code, no graphics hooks, and no fake keystrokes. That is the Easy Anti-Cheat-safe way to do this. Your matches stay in a `data` folder on this PC.

## Run it

1. Install Python 3.10 or newer from [python.org](https://www.python.org/downloads/). On the installer, check **Add python.exe to PATH**.
2. Double-click `run.bat`.
3. The first launch installs the pieces it needs. Later launches are quicker.
4. Leave Chest Tracker open while you play. Closing the window keeps it in the system tray. Use **Quit** when you are done.

## Fortnite

Set **Display Mode** to **Borderless Windowed**. Fullscreen hides the HUD from normal screen capture, so the counter would stop seeing chests.

## Calibrate (about 15 seconds)

1. Break or search a chest so the **Chest XP** popup is on screen.
2. Press **F4** and drag a tight box around that Chest XP popup. Searched chests and broken chests both count, even when you never hold E.
3. Optional: when an **Ammo Box** popup is showing, click **Snap Ammo Box ignore** so ammo boxes are not counted.
4. Press **F6** to start, or tap your **+1 Chest** key (default **F8**). One press adds a chest and starts the timer if a match is not running. Change that key on the Hotkeys page. It is not blocked by the detection cooldown.

The badge on the overlay should say **Screen + Key**. **WATCHING** means it is counting. **PAUSED** means detection is paused. **IDLE** means no match is running.

Open one chest, then look at **Last hold** on the Detection page. If it says the hold was too long, click **Typical chest**. The fast window (0.45–0.65 seconds) is the default. Real chests are often a little slower.

## Game audio

Chest Tracker can also count a chest from the sound of opening or breaking it. It hears what the PC is already playing, through a Windows speaker loopback (WASAPI). It does not use the microphone, and it does not touch Fortnite. The screen popup and the +1 key keep working either way.

Sound detection stays **off** until you calibrate it.

1. Open the **Detection** page.
2. Click **Record chest sound**.
3. Within about 4 seconds, open or break one chest. Stand close, and keep music and voice chat quiet for that take.
4. Turn on **Count chests from game audio**.
5. If chests are missed, raise **Sensitivity**. If other sounds get counted, lower it.

Click **Record chest sound** again any time to replace the fingerprint. It is saved as `data/chest_sound.npz`, in the same data folder as your settings and matches.

The golden-chest hum you hear just from standing nearby is ignored. Ammo boxes are not counted. If the chest sound, the Chest XP popup, and the +1 key (F8 unless you changed it) all notice the same chest within about 2.5 seconds, it is counted once.

Loud music, Discord, or other voice chat playing through the same speakers can cover the chest or cause an extra count. Turn that mix down, or turn sound detection off, if the count starts to drift.

## Overlay

The live count keeps going for the whole match: 31, 32, 33, and onward. Until you hit the milestone it reads `18 / 30`. After that the big number is the real total, the bar stays full, and a **Goal met** mark appears. The timer is the match clock. Pace uses every chest, including the ones after 30. **Time to 30** locks on the 30th chest and does not move. The saved match keeps every chest and its timestamp.

The overlay is draggable. **Lock** (or **F12**) makes clicks pass through to the game. Press **F12** again to move it. **F11** hides it. The count keeps going while it is hidden.

Hitting 30 turns the panel gold and, unless you turned it off, plays a short chime.

## Hotkeys

| Key | Action |
| --- | --- |
| F4 | Calibrate from the screen |
| F6 | Start or end the match |
| F7 | Reset the current match |
| F8 | +1 Chest (one tap, starts the match if needed) |
| F9 | Remove the latest chest |
| F10 | Pause or resume detection |
| F11 | Show or hide the overlay |
| F12 | Lock or unlock the overlay |

Every key can be changed on the Hotkeys page. The interact key defaults to **E** and is changed on the Detection page. Fix the count with F8 and F9 before you end the match.

## History

End the match with **F6** or **End and save**. The History page shows recent games, your best time to 30, and your average chests per game. **Export CSV** writes a spreadsheet. Files live in the `data` folder next to the app.

## Build a double-click app

After `run.bat` has succeeded once, double-click `build-exe.bat`. When it finishes, open `dist\ChestTracker` and start `ChestTracker.exe`. Copy that whole folder if you want to move the app. The `data` folder beside the exe holds your settings and matches.

## If a chest is missed or counted twice

- Missed by the key: raise the longest hold, or choose **Typical chest**.
- Missed by the sound: raise Sensitivity, or record the chest sound again with the room quieter. Loud music or Discord on the same output can hide the chest.
- Missed by the screen: calibrate again on the current prompt. A Fortnite HUD change needs a new snapshot. **Key Backup** mode keeps counting from the interact key alone.
- Counted twice: raise the cooldown a little, and draw the calibration box only around the prompt.
- The screen preview says it cannot see the game: switch Fortnite to Borderless Windowed and calibrate again.

Details from a failed start are written to `data\log.txt`.

## Check the install

```bat
set PYTHONPATH=src
.venv\Scripts\python.exe -m chesttracker --check
```

That runs the timer, detection, and history checks without opening a window.
