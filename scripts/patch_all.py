#!/usr/bin/env python3
"""
Apply every fix to CrimsonCollection.asi v1.3.10 for Crimson Desert 2.07.x, in order:
  1. patch_crimson_collection.py  (map pins; community patch, asks for the paths once)
  2. patch_lore.py                (things to read / recipes from what the game knows)
  3. patch_goto.py                ("Go there" places the game's marker)  [skip with --no-goto]
  4. patch_hero.py                (pins also when playing Damiane / Oongka; Echiryuutei's method)
     or, with --hero-experimental, patch_hero_experimental.py
                                  (own-actor method: pins, bags and knowledge from the main hero; experimental, not tested in game)

Usage:
    python patch_all.py              # apply
    python patch_all.py --hero-experimental   # experimental hero fix instead of patch_hero.py
    python patch_all.py --no-hero    # skip step 4
    python patch_all.py --no-goto    # skip step 3
    python patch_all.py --dry-run    # check everything, write nothing

patch_crimson_collection.py (TheForking, public domain) is included in this folder.
"""
import json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PINS = os.path.join(HERE, "patch_crimson_collection.py")
CONFIG = os.path.join(HERE, "patch_config.json")


def run(args):
    print("\n>>> " + " ".join(os.path.basename(a) if a.endswith(".py") else a for a in args[1:]))
    r = subprocess.call(args, cwd=HERE)
    if r != 0:
        print("\nStopped: the step above failed. Steps before it are kept; see its message.")
        sys.exit(r)


def main():
    dry = "--dry-run" in sys.argv
    if not os.path.isfile(PINS):
        print(__doc__)
        print("patch_crimson_collection.py is missing from this folder.")
        sys.exit(1)
    py = sys.executable
    run([py, PINS] + (["--dry-run"] if dry else []))
    try:
        with open(CONFIG, encoding="utf-8") as f:
            cfg = json.load(f)
        exe, asi = cfg["exe"], cfg["asi"]
    except (OSError, ValueError, KeyError):
        print(f"\nCould not read the paths from {CONFIG}. Run patch_crimson_collection.py once first.")
        sys.exit(1)
    extra = ["--dry-run"] if dry else []
    if dry:
        print("\n(dry run: the next steps are checked against the file as it is now,\n"
              " so on an unpatched file they report that the pins patch is missing)")
    run([py, os.path.join(HERE, "patch_lore.py"), exe, asi] + extra)
    if "--no-goto" not in sys.argv:
        run([py, os.path.join(HERE, "patch_goto.py"), exe, asi] + extra)
    if "--no-hero" not in sys.argv:
        hero = "patch_hero_experimental.py" if "--hero-experimental" in sys.argv else "patch_hero.py"
        run([py, os.path.join(HERE, hero), asi] + extra)
    print("\nDone." if not dry else "\nDry run finished.")


if __name__ == "__main__":
    main()
