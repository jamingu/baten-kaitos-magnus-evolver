# Magnus Evolver for Baten Kaitos I & II HD Remaster

DISCLAIMER: built and tested against Baten Kaitos I only. Baten Kaitos II may
use a different save layout and is not confirmed to work.

## What this is

A small tool that edits your save file directly to instantly evolve any
Magnus you choose, skipping the real-world wait (some Magnus take hundreds
of hours of actual play time to age naturally — Shampoo is the worst
offender, at 336 hours).

It does not run alongside the game, inject into its process, or modify any
game files — it only edits your own save data, and only when you tell it to.

The distributed `MagnusEvolver.exe` is a [PyInstaller](https://pyinstaller.org/)
build of `tools/evolve_save_gui.py`. **If your antivirus/scanner flags the
exe**: this is a well-known false positive affecting PyInstaller output in
general (unsigned, self-extracting single-file binaries with no reputation
history trip generic heuristics — see PyInstaller's own
[FAQ entry](https://github.com/pyinstaller/pyinstaller/wiki/FAQ) on this).
Nothing in this repository does anything other than read/write a local save
file. Build it yourself from source below to verify.

## Repository layout

- `tools/` — the actual save-editing tool (Python + tkinter), what
  `MagnusEvolver.exe` is built from.
  - `evolve_save_gui.py` — the GUI entry point.
  - `evolve_save.py` — a CLI equivalent (same logic, no GUI).
  - `magnus_core.py` — shared save-parsing/editing logic used by both.
  - `make_icon.py` — generates `icon.ico` (an original hourglass+sparkle
    design, no game assets used).
  - `evolution_recipes.json` — static data: every Magnus's evolution target
    and time threshold, as read from the game's own data tables.
- `plugin/` — a BepInEx IL2CPP plugin used *once during development* to
  generate `evolution_recipes.json` by reading the game's own
  `MagnusLogicUtil.getMagnusRom()` data table for every Magnus ID. **This is
  not distributed to end users and is not part of `MagnusEvolver.exe`** —
  included here purely for transparency about how the recipe data was
  produced. It requires the game and BepInEx installed to build/run and
  isn't needed to build the actual tool.

## How the save editing works

The game's save format is big-endian (a holdover from the original GameCube
release). Each Magnus record is located by its 2-byte ID field; combat/card
Magnus records are spaced 20 bytes apart, quest (world-map) Magnus records 8
bytes apart — `sortCategory == 250` in the game's own data is how quest
Magnus are distinguished from combat Magnus. "Evolving" a Magnus is a single
2-byte write: the tool verifies the byte at that offset still matches what
it expects immediately before writing, and refuses to write otherwise. A
backup of the save file is made automatically before any write.

## Building `MagnusEvolver.exe` yourself

Prerequisites: Python 3.11+ (developed/tested on 3.14) and pip.

```
cd tools
pip install pyinstaller
pip install pillow          # only needed if you want to regenerate icon.ico

# optional: regenerate icon.ico from make_icon.py (a copy is already committed)
python make_icon.py

pyinstaller --onefile --windowed --icon icon.ico ^
  --add-data "evolution_recipes.json;." ^
  --add-data "icon.ico;." ^
  --name MagnusEvolver evolve_save_gui.py
```

The resulting `dist/MagnusEvolver.exe` is what's distributed on Nexus Mods,
byte-for-byte reproducible from this source (aside from PyInstaller's own
build-time timestamp/machine-specific metadata, which varies run to run —
this is normal for PyInstaller and not something we control).

## Installation (for end users)

1. Extract `MagnusEvolver.exe` into the game's install folder (same folder
   as `Batenkaitos.exe`).
2. Close the game if it's running.
3. Run `MagnusEvolver.exe`. It auto-detects your most recently played save
   file (`Batenkaitos_Data\sd\py\dataN`) and lists every Magnus eligible to
   evolve, split into Quest and Combat sections.
4. Check the boxes for whichever Magnus you want to evolve now, click
   "Evolve Selected". A backup of your save is made automatically first.
5. Load that save in-game to see the change.

If auto-detection picks the wrong save slot, use "Change..." to browse for
a different one manually.

## Safety

- Always keep your own backup of your save folder before using any save
  editing tool.
- This tool only ever writes the exact 2 bytes of the Magnus ID being
  evolved, after verifying the current bytes match what it expects — it
  refuses to write if the file doesn't match (e.g. it was already edited by
  something else since the scan).
- Save files live in `<game folder>\Batenkaitos_Data\sd\py\`.
