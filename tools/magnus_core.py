"""
Shared save-scanning/editing logic for the Baten Kaitos Magnus evolution
tools (both evolve_save.py, the CLI, and evolve_save_gui.py, the GUI).

See evolve_save.py's module docstring for the full background on why this
works the way it does (big-endian save format, record strides, the
quest-Magnus threshold data being unreliable, etc.).
"""

from __future__ import annotations

import json
import shutil
import struct
from dataclasses import dataclass
from pathlib import Path

# Combat/card Magnus (battle deck) records are found by scanning the whole
# save file for a 2-byte id with a same-stride neighbor 20 bytes away (they
# carry extra stat/spirit fields). Quest Magnus don't work this way at all -
# they live in SystemData.gQCard, a small *fixed-location* array (confirmed
# identical across five independent save files: offset 1824, 8 slots of 8
# bytes each - 4-byte id followed by a 4-byte "time" field whose relationship
# to gTimeCount we haven't figured out, hence no quest wait-time display).
# sortCategory==250 is how the game itself marks quest Magnus.
COMBAT_STRIDE = 20
QUEST_SORT_CATEGORY = 250

GQCARD_OFFSET = 1824
GQCARD_SLOTS = 8
GQCARD_RECORD_SIZE = 8  # 4-byte id + 4-byte time
GQCARD_BLANK_ID = 1150  # "Blank Magnus" - the placeholder filling empty slots, not a real held item

SAVE_SUBPATH = ("Batenkaitos_Data", "sd", "py")


@dataclass
class Recipe:
    id: int
    name: str
    target_id: int
    target_name: str
    threshold_seconds: int
    is_quest: bool

    @property
    def has_known_evolution(self) -> bool:
        # Some quest Magnus (e.g. "Family Tree") are permanent keepsakes with
        # no evolution at all - the game's own data confirms target_id==0 for
        # these, not a gap in what we've captured.
        return self.target_id != 0


@dataclass
class FoundRecord:
    offset: int
    id: int
    recipe: Recipe
    id_width: int
    high_confidence: bool


def load_recipes(path: Path) -> dict[int, Recipe]:
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)

    recipes = {}
    for r in raw:
        is_quest = r.get("sortCategory") == QUEST_SORT_CATEGORY

        # Quest Magnus thresholds read from the game's data are known-wrong -
        # MagnusLogicUtil.getMagnusRom() returns exactly 3600 seconds for
        # every single (evolving) quest Magnus regardless of its real
        # duration (verified against several real, community-sourced values
        # that ranged from 1h to 50h while our reading stayed flat at 1h).
        # Zero it out here so nothing downstream displays a number we know is
        # fabricated. Non-evolving quest Magnus (targetId==0) already read 0.
        threshold = 0 if is_quest else r["thresholdSeconds"]

        # A handful of non-quest ids (e.g. the "Le Soleil"/"Le Jugement"
        # tarot-card-like entries, threshold=3 seconds) aren't real "wait N
        # hours" Magnus evolutions - some unrelated system (a card minigame
        # animation?) reuses the same Rom fields. Every genuine combat/card
        # evolution recipe confirmed so far sits at 1800+ seconds (30+ min);
        # these noise ids also collide constantly with unrelated save bytes.
        if not is_quest and threshold < 1800:
            continue

        recipes[r["id"]] = Recipe(r["id"], r["name"], r["targetId"], r["targetName"], threshold, is_quest)

    return recipes


def find_all_offsets(data: bytes, magnus_id: int) -> list[int]:
    pattern = struct.pack(">h", magnus_id)
    offsets = []
    start = 0
    while True:
        idx = data.find(pattern, start)
        if idx == -1:
            break
        offsets.append(idx)
        start = idx + 1
    return offsets


def find_quest_records(data: bytes, recipes: dict[int, Recipe]) -> list[FoundRecord]:
    """
    Read SystemData.gQCard directly - a fixed-location, fixed-size array (see
    the offset/size constants above), rather than scanning the file. This is
    the only way quest Magnus are actually stored; a generic byte scan (as
    used for combat Magnus) reliably finds nothing here since real quest
    holdings never happen to match the required neighbor-stride pattern.
    """
    found: list[FoundRecord] = []
    for slot in range(GQCARD_SLOTS):
        offset = GQCARD_OFFSET + slot * GQCARD_RECORD_SIZE
        if offset + 4 > len(data):
            continue
        magnus_id = struct.unpack(">i", data[offset:offset + 4])[0]
        if magnus_id == GQCARD_BLANK_ID:
            continue
        recipe = recipes.get(magnus_id)
        if recipe is None or not recipe.is_quest:
            continue
        found.append(FoundRecord(offset, magnus_id, recipe, id_width=4, high_confidence=True))
    return found


def find_combat_records(data: bytes, recipes: dict[int, Recipe]) -> list[FoundRecord]:
    """
    Scan raw save bytes for evolvable combat/card Magnus records.

    A single ID match is unreliable on its own (low ids can collide with
    unrelated data all over the file - we learned this the hard way).
    Preferred evidence: a neighboring hit at exactly the record stride (20
    bytes) away, since real record arrays cluster this way and coincidental
    byte matches essentially never do. But as holdings dwindle (e.g. only one
    of a kind left un-evolved), a real record can end up with no filled
    neighbor at all - so isolated hits are still reported, just flagged as
    lower confidence instead of silently dropped.
    """
    all_hits: list[tuple[int, int]] = []
    for magnus_id in recipes:
        for off in find_all_offsets(data, magnus_id):
            all_hits.append((off, magnus_id))
    all_hits.sort()
    by_offset = {off: id_ for off, id_ in all_hits}

    found: list[FoundRecord] = []

    for off, id_ in all_hits:
        recipe = recipes[id_]
        neighbors_are_hits = (off - COMBAT_STRIDE in by_offset) or (off + COMBAT_STRIDE in by_offset)
        found.append(FoundRecord(off, id_, recipe, id_width=2, high_confidence=neighbors_are_hits))

    return found


def find_evolvable_records(data: bytes, recipes: dict[int, Recipe]) -> list[FoundRecord]:
    quest_recipes = {id_: r for id_, r in recipes.items() if r.is_quest}
    combat_recipes = {id_: r for id_, r in recipes.items() if not r.is_quest}

    found = find_quest_records(data, quest_recipes) + find_combat_records(data, combat_recipes)
    found.sort(key=lambda r: (not r.high_confidence, r.offset))
    return found


def patch_offset(path: Path, offset: int, expected_id: int, new_id: int, id_width: int = 2) -> None:
    fmt = ">i" if id_width == 4 else ">h"
    data = bytearray(path.read_bytes())
    actual = struct.unpack(fmt, data[offset:offset + id_width])[0]
    if actual != expected_id:
        raise ValueError(f"offset {offset}: expected id {expected_id}, found {actual} - refusing to patch, file may have changed")
    data[offset:offset + id_width] = struct.pack(fmt, new_id)
    path.write_bytes(data)


def make_backup(path: Path) -> Path:
    backup_path = path.with_name(path.name + ".bak")
    n = 1
    while backup_path.exists():
        backup_path = path.with_name(f"{path.name}.bak{n}")
        n += 1
    shutil.copy2(path, backup_path)
    return backup_path


def find_active_save(root: Path) -> Path | None:
    """
    Auto-detect the active save slot: Batenkaitos_Data/sd/py/dataN, whichever
    was modified most recently (the game doesn't consistently reuse the same
    slot number - a "new" save can land in a different dataN each time).
    """
    save_dir = root.joinpath(*SAVE_SUBPATH)
    if not save_dir.is_dir():
        return None

    candidates = [
        p for p in save_dir.glob("data*")
        if p.is_file() and ".bak" not in p.suffixes and "." not in p.name[len("data"):]
    ]
    if not candidates:
        return None

    return max(candidates, key=lambda p: p.stat().st_mtime)


def find_recipes_path(extra_search_dir: Path | None = None) -> Path | None:
    candidates = []
    if extra_search_dir is not None:
        candidates.append(extra_search_dir / "evolution_recipes.json")
    candidates.append(Path(__file__).parent / "evolution_recipes.json")
    return next((c for c in candidates if c.exists()), None)
