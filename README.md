# Crimson Collection 1.3.10 — fixes for Crimson Desert 2.07.x

Unofficial patch scripts that make **[Crimson Collection](https://www.nexusmods.com/crimsondesert/mods/4190) v1.3.10** work again on **Crimson Desert 2.07.x**.

Game update 2.07 removed the class names (RTTI) that the mod used to find parts of the game. The scripts patch **your own copy** of `CrimsonCollection.asi` so it finds those parts another way. No modified mod files are distributed here, only the scripts.

Not affiliated with the mod's author. Use at your own risk and keep a backup of your saves.

## What each fix does

| Fix | Script | What comes back | Tested in game |
|---|---|---|---|
| **Pins** | `patch_crimson_collection.py` (community patch, [separate repo](https://github.com/GauthierPLM/crimson-collection-patcher)) | The Collection's pins on the map and mini-map | Yes, several players |
| **Lore** | `patch_lore.py` | Things to read (and cooking recipes) tick themselves from what the game knows, including what you read before installing the mod | Yes, one play session |
| **Go there** | `patch_goto.py` | "Go there" places the game's own destination marker | **Not yet** |

The fixes build on each other: **Lore** and **Go there** need **Pins** to be applied first.

## Which version should I use?

- **Latest: Pins + Lore + Go there.** Everything this repo can fix. "Go there" has not been tried in game yet.
- **Safest: Pins + Lore.** Both tested in game. Pick this one if "Go there" misbehaves.
- **Pins only.** The community patch on its own.

To switch, restore the original mod (see below) and patch again with the set you want.

## What is still not fixed

These still use class names the game no longer has. They work in a reduced way: they catch up **when the game saves** instead of at once.

- Mounts and pets tick from your save file, not from the game's memory.
- Gear you are wearing ticks from your save file (gear that passes through your bag still ticks at once).
- Abyss challenges tick when the game saves (the mod says so in its log).
- Not caused by 2.07: the crash when you open the inventory after tracking an item (reported by controller players since early December).

## How to patch

You need **Python 3.8 or newer**. On Windows, install it from [python.org](https://www.python.org/downloads/) and tick *"Add python.exe to PATH"*.

1. **Close the game.**
2. Download this repo (green **Code** button → **Download ZIP**) and unpack it.
3. Download `patch_crimson_collection.py` from [GauthierPLM/crimson-collection-patcher](https://github.com/GauthierPLM/crimson-collection-patcher) and put it in the `scripts` folder, next to the other scripts.
4. Open a terminal in the `scripts` folder and run:
   ```
   python patch_all.py
   ```
   For Pins + Lore only, run `python patch_all.py --no-goto` instead.
5. On the first run it asks where `CrimsonDesert.exe` and `CrimsonCollection.asi` are. Pasting the game's `bin64` folder works for both. The answers are saved in `patch_config.json`.
6. Wait for `Done.` and start the game.

`python patch_all.py --dry-run` runs the checks without writing anything.

The scripts also work one by one. Run the pins patch first, then the other two in any order:
```
python patch_crimson_collection.py
python patch_lore.py  "<path to CrimsonDesert.exe>" "<path to CrimsonCollection.asi>"
python patch_goto.py  "<path to CrimsonDesert.exe>" "<path to CrimsonCollection.asi>"
```

### Safety

- **Checks before writing.** A script writes nothing unless the mod is exactly v1.3.10 and everything it looks for in the game is found once and only once. Otherwise it stops with `ABORTED: ...` and leaves the file alone.
- **Backups before patching.** Each script saves a copy first, and an existing backup is never overwritten:
  - `CrimsonCollection.asi.bak` — the original mod (from the pins patch);
  - `CrimsonCollection.asi.prelore.bak` — before the lore fix;
  - `CrimsonCollection.asi.pregoto.bak` — before the Go there fix.
- **Safe to run again.** Running `patch_all.py` a second time ends with the same file.
- **Mod managers can undo it.** A mod manager (DMM) may put the original `CrimsonCollection.asi` back when it deploys mods. If the fixes stop working after that, run `patch_all.py` again.

### Going back to the original

```
python patch_crimson_collection.py --restore
```
This puts back `CrimsonCollection.asi.bak`, the original mod.

### Running only the pins script again

If you run `patch_crimson_collection.py` alone on a file that already has the other fixes, it says *"Mod was patched before (other game build?) - re-patching from the .bak"*. It then rebuilds the file with **pins only**. Run `patch_all.py` (or `patch_lore.py` / `patch_goto.py`) again afterwards.

## How to check that it works

Look in `CrimsonCollection.log`, next to the mod in `bin64`.

- **Lore** works if you see
  `[lore] knowledge: handler +0xDB16B0, learning +0xB70FB0, manager at ...`
  and no `[lore] ... is not there` or `... shape differs`. In the window, the things to read you have already read get ticked.
- **Go there** works if you see
  `[waypoint] the game's destination queue: handler +0xD69480, ...`
  and not `the game's destination message was not found`. Pressing "Go there" places the game's marker.

The addresses above are for the 2.07 build these scripts were made on. On another build the scripts find the new places themselves, or stop without writing anything.

## Credits

- **Sisionestla** — Crimson Collection.
- **Echiryuutei** — found the pins fix.
- **TheForking** — [crimson-collection-patcher](https://github.com/GauthierPLM/crimson-collection-patcher), the pins script these scripts build on.
- **Seth** — [Master Looter](https://github.com/shin2344234/master-looter), the base of the mod.

Technical notes for the mod's author: [NOTES_FOR_AUTHOR.md](NOTES_FOR_AUTHOR.md).
