#!/usr/bin/env python3
"""
Baten Kaitos I & II HD Remaster - Magnus evolution save editor (CLI).

Directly edits a save file to instantly evolve Magnus (quest items like
Pow Milk Yogurt -> Pow Milk Cheese, or combat/card Magnus like the Aura/Yell
series) instead of waiting real hours for them to age naturally.

Background: the game's in-memory MagnusData objects reachable through
BepInEx/Harmony (the UI layer) turn out to be rebuilt from the save data on
every screen refresh, so editing them live never sticks. Editing the save
file directly works, but the game's save format is big-endian (inherited
from the original GameCube release, which used a big-endian PowerPC CPU)
even though everything else on a PC is little-endian - this tripped us up
once already, so it's the first thing to get right.

Requires evolution_recipes.json, produced by the MagnusTimer BepInEx plugin
(dumps MagnusLogicUtil.getMagnusRom() for every Magnus ID with a pending
evolution).

Usage:
    python evolve_save.py [path-to-save-data-file] [--recipes evolution_recipes.json] [--show-unconfirmed]

If no save file path is given, auto-detects it as Batenkaitos_Data/sd/py/dataN
(whichever slot was modified most recently) relative to this script's folder
- point that at the game's install root.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from magnus_core import find_active_save, find_evolvable_records, find_recipes_path, load_recipes, make_backup, patch_offset


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("save_file", type=Path, nargs="?", default=None, help="Path to the save data file (e.g. .../sd/py/data0). Auto-detected if omitted.")
    parser.add_argument("--recipes", type=Path, default=None, help="Path to evolution_recipes.json (default: search common locations)")
    parser.add_argument("--show-unconfirmed", action="store_true", help="Also list isolated (unconfirmed) matches - noisier, but catches items with no other evolvable neighbor left in their record block")
    args = parser.parse_args()

    recipes_path = args.recipes or find_recipes_path()
    if recipes_path is None:
        print("Could not find evolution_recipes.json - pass --recipes explicitly.", file=sys.stderr)
        sys.exit(1)

    save_file = args.save_file
    if save_file is None:
        save_file = find_active_save(Path(__file__).parent)
        if save_file is None:
            print("Could not auto-detect a save file - pass the path explicitly.", file=sys.stderr)
            sys.exit(1)
        print(f"Auto-detected save file: {save_file}")

    if not save_file.exists():
        print(f"Save file not found: {save_file}", file=sys.stderr)
        sys.exit(1)

    recipes = load_recipes(recipes_path)
    data = save_file.read_bytes()
    all_found = find_evolvable_records(data, recipes)

    # Quest Magnus with no known evolution (e.g. permanent keepsakes like
    # "Family Tree") are shown for visibility only - we have no game-verified
    # target id to patch them to, so they're never selectable.
    info_only = [r for r in all_found if r.recipe.is_quest and not r.recipe.has_known_evolution]
    all_records = [r for r in all_found if r.recipe.has_known_evolution]

    hidden_count = sum(1 for r in all_records if not r.high_confidence)
    records = all_records if args.show_unconfirmed else [r for r in all_records if r.high_confidence]

    if not records and not info_only:
        print("No evolvable Magnus found in this save file.")
        if hidden_count:
            print(f"({hidden_count} unconfirmed/low-confidence match(es) hidden - rerun with --show-unconfirmed to see them)")
        return

    print(f"Found {len(records)} evolvable Magnus in {save_file.name}:")
    if hidden_count and not args.show_unconfirmed:
        print(f"({hidden_count} additional unconfirmed match(es) hidden - rerun with --show-unconfirmed to see them)")
    print()

    # Index numbers stay continuous across both sections so "evolve 3,7,12"
    # still works regardless of which group an item is in.
    quest_records = [(i, r) for i, r in enumerate(records) if r.recipe.is_quest]
    combat_records = [(i, r) for i, r in enumerate(records) if not r.recipe.is_quest]

    if quest_records:
        print("--- Quest Magnus (world map items - real wait time unknown, not shown) ---")
        for i, rec in quest_records:
            flag = "" if rec.high_confidence else "  [unconfirmed - verify in-game before evolving]"
            print(f"  [{i}] {rec.recipe.name} -> {rec.recipe.target_name}{flag}")
        print()

    if combat_records:
        print("--- Combat Magnus (battle deck) ---")
        for i, rec in combat_records:
            hours = rec.recipe.threshold_seconds / 3600
            flag = "" if rec.high_confidence else "  [unconfirmed - verify in-game before evolving]"
            print(f"  [{i}] {rec.recipe.name} -> {rec.recipe.target_name}  ({hours:.1f}h threshold){flag}")
        print()

    if info_only:
        print("--- Quest Magnus detected but not evolvable (no known evolution) ---")
        for rec in info_only:
            print(f"  {rec.recipe.name}")
        print()

    if not records:
        return

    print("Enter numbers to evolve (comma-separated), 'all', or blank to quit:")
    choice = input("> ").strip()
    if not choice:
        return

    if choice.lower() == "all":
        selected = records
    else:
        try:
            indices = [int(x.strip()) for x in choice.split(",")]
            selected = [records[i] for i in indices]
        except (ValueError, IndexError):
            print("Invalid selection.", file=sys.stderr)
            sys.exit(1)

    backup_path = make_backup(save_file)
    print(f"\nBacked up to {backup_path}")

    for rec in selected:
        patch_offset(save_file, rec.offset, rec.id, rec.recipe.target_id, id_width=rec.id_width)
        print(f"Evolved {rec.recipe.name} -> {rec.recipe.target_name} (offset {rec.offset})")

    print(f"\nDone. Load this save in-game to see the change.")
    print(f"If anything looks wrong, restore from: {backup_path}")


if __name__ == "__main__":
    main()
