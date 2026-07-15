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

# Record stride (bytes between consecutive Magnus ID fields) differs by
# category - quest Magnus (world-map items, 8 bytes/record) are packed
# tighter than combat/card Magnus (battle deck, 20 bytes/record - they carry
# extra stat/spirit fields). sortCategory==250 is how the game itself marks
# quest Magnus (confirmed against every known quest/combat item so far).
QUEST_STRIDE = 8
COMBAT_STRIDE = 20
QUEST_SORT_CATEGORY = 250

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
    def stride(self) -> int:
        return QUEST_STRIDE if self.is_quest else COMBAT_STRIDE


@dataclass
class FoundRecord:
    offset: int
    id: int
    recipe: Recipe
    stride: int
    high_confidence: bool


def load_recipes(path: Path) -> dict[int, Recipe]:
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)

    recipes = {}
    for r in raw:
        is_quest = r.get("sortCategory") == QUEST_SORT_CATEGORY

        # Quest Magnus thresholds read from the game's data are known-wrong -
        # MagnusLogicUtil.getMagnusRom() returns exactly 3600 seconds for
        # every single quest Magnus regardless of its real duration (verified
        # against several real, community-sourced values that ranged from 1h
        # to 50h while our reading stayed flat at 1h). Zero it out here so
        # nothing downstream displays a number we know is fabricated.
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


def find_evolvable_records(data: bytes, recipes: dict[int, Recipe]) -> list[FoundRecord]:
    """
    Scan raw save bytes for evolvable Magnus records.

    A single ID match is unreliable on its own (low ids can collide with
    unrelated data all over the file - we learned this the hard way).
    Preferred evidence: a neighboring hit at exactly the id's own record
    stride away, since real record arrays cluster this way and coincidental
    byte matches essentially never do. But as holdings dwindle (e.g. only
    one quest Magnus left un-evolved), a real record can end up with no
    filled neighbor at all - so isolated hits are still reported, just
    flagged as lower confidence instead of silently dropped.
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

        # Each Magnus only ever lives in one record type (quest or combat),
        # so only its own category's stride counts as a real match - this
        # also rules out a lot of the coincidental noise a same-id-any-stride
        # check would let through.
        stride = recipe.stride
        neighbors_are_hits = (off - stride in by_offset) or (off + stride in by_offset)

        found.append(FoundRecord(off, id_, recipe, stride, high_confidence=neighbors_are_hits))

    found.sort(key=lambda r: (not r.high_confidence, r.offset))
    return found


def patch_offset(path: Path, offset: int, expected_id: int, new_id: int) -> None:
    data = bytearray(path.read_bytes())
    actual = struct.unpack(">h", data[offset:offset + 2])[0]
    if actual != expected_id:
        raise ValueError(f"offset {offset}: expected id {expected_id}, found {actual} - refusing to patch, file may have changed")
    data[offset:offset + 2] = struct.pack(">h", new_id)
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
