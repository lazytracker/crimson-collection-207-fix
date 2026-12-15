# Technical notes for the author of Crimson Collection

These notes describe what the scripts in this repo change in `CrimsonCollection.asi` v1.3.10, how each target in the game was found, and every place where the result is a guess, a shortcut or a known loss. They come from static disassembly of the mod and the game, plus play-session logs from one player. The Lore and Go there fixes were confirmed in game by that player (one session each).

## Builds these notes refer to

- **Mod:** v1.3.10, "built Nov 27 2026 13:03:55". Original `CrimsonCollection.asi` SHA-256 `2548741a15127c0f34f9c9ee31139e3047c32459eaf44e793b9f285f965e983a`.
- **Game:** `CrimsonDesert.exe` 2.07.x, SHA-256 `99663eedd467a04b4c79dc1bd250003c9be49e39043eba853052efdb0c4ada8b`.
  - **No game-class RTTI.** The exe keeps 1,665 `.?AV` names and none of them is a `pa::` game class. Two `uiCommonScript` classes the mod uses still resolve (see the last section).
  - **Version number mismatch, possibly.** The mod logs this exe as `1.0.0.3840`. The Master Looter sources name `1.0.0.3999` as the first build without RTTI. Either the version is read from a resource that was not bumped, or the numbering differs. Not investigated.

All addresses below are RVAs. Mod addresses refer to the v1.3.10 `.asi`, game addresses to the exe above.

## 1. Pins (community patch, not written by us)

Script: [GauthierPLM/crimson-collection-patcher](https://github.com/GauthierPLM/crimson-collection-patcher). The method was found by Echiryuutei. We reviewed it and built on top of it.

- **`0x5CA01` / `0x5CAA3`** (17 bytes each). The RTTI handler lookups (`call 0x45940`) become `rbx = exe_base + site`. Here `site` is the **start of the matched code pattern inside the handler**, not the handler's entry. The mod's own scan then matches at offset 0, so everything after it works unchanged.
- **Choosing the create handler.** The create pattern matches **two** places in this exe (`0xD60598` and `0xD68071`). The script picks `0xD68071` because its handler sits in the message-handler table right before the remove handler's. We checked that table independently: three-pointer entries `[0xD0EF80, 0xD0EF10, handler]`, with create at slot `0x5BECF38` and remove at `0x5BECF50`.
- **`0x43780` rewritten** (the `longlong fn(char* className, longlong* cacheOut)` component finder).
  - It now answers **only** `ClientSelfContentsMiscActorComponent`. The name is recognised by `"Clie"` at +4 and `"Cont"` at +0xE.
  - The path is: player actor (`0x12AF40`) → `[+0x68]` → `[+0x168]`, accepted only if `[comp+8] == actor`.
  - **Any other class name returns 0** and writes 0 to `*cacheOut`.
  - The original cache check (re-validating `*cacheOut` by RTTI name) is gone, so the component is looked up again on every call.
  - Callers: `0x5FF20` (pins) and `0x685D0`. The latter also asks for `ServerContentsMiscActorComponent` (cache `0x2E4F10`), which now always gets 0. `0x685D0` only writes the diagnostic line `[waypoint] %s %p: destination %s`.

## 2. Lore / knowledge (`patch_lore.py`)

On 2.07 the log said `[lore] knowledge: the handler of TrocTrLearnKnowledgeListAck is not there`. Three RTTI dependencies were on this path, plus one shape check that the compiler changed.

| # | Where | Bytes | Change |
|---|---|---|---|
| 1 | `0x5C5F4` in `0x5C5D0` | 42 | `call 0x45940` + `mov r13,rax` + the "not there" branch → `r13 = exe_base + handler`, then NOPs falling through to `0x5C61E` (the found path). |
| 2 | `0x46AC0` in `0x46A40` | 29 | `RttiName(comp)` + `strcmp(".?AVClientKnowledgeActorComponent@pa@@")` → `call helper(comp, [rsp+38h])`; on false, jump to `0x46AE7` as before. |
| 3 | `0x43890` | 244 | The helper, in the int3 tail that the pins rewrite leaves inside `0x43780`'s range. |
| 4 | `0x1EFFF8` | 35 | The **fallback** "infos" pattern string `49 8D 78 08 48 85 FF 74 ?? 0F B7 3F` → `49 8D 40 08 48 85 C0 74 ?? 41 B9 FF` (same length). |
| 5 | `0x46DCC` in `0x46D40` | 41 | The test that the manager's RTTI name contains `"KnowledgeInfoManager"` → `jmp 0x46DF5`. |

### How the handler was found

The script scans the exe with **the mod's own shape checks**:
- the component pattern within 0x800 of a function's start;
- the call pattern within 0x80 after it;
- in the called "learning" function, the manager, count and learned-records patterns, plus the new infos form.

This gives exactly one candidate, `0xDB16B0`, with learning function `0xB70FB0`. Two independent confirmations:
- **Table slot.** It sits in a handler table (slot `0x5BEC110`, same three-pointer format as the pin handlers).
- **String reference.** At `0xDB1AB9` it references the string `"TrocTrLearnKnowledgeListAck ..."` at `0x5C29690`, one of the few message names left in plain text in the exe.

### What the log showed after the fix (one session)

```
[lore] knowledge: handler +0xDB16B0, learning +0xB70FB0, manager at +0x70A70A0 (count +0x5C, infos +0x70), component at [[actor+0x68]+0x150], records at +0x18
[lore] knowledge: the game has 7634, 1527 of the 1528 this add-on looks for
[cooking] knowledge: 52 recipe(s) learned of 217 (0 not in this game's list, taken as known)
[lore] 1 thing(s) to read ticked from what the game knows
```

The `[cooking] knowledge` line did not appear before the fix. Recipes read through the same manager.

### Shortcuts and known inaccuracies

- **Component check is structural, not class-based.** The helper accepts the pointer read from `[[actor+0x68]+0x150]` if `[[comp+8]+0x68] == [actor+0x68]`. That is the same owner relation your fallback scan in `0x46A40` checks, but without the class identity. Reads go through your guarded `0x128830`. A wrong object at that offset whose `+8` happens to point back to the same owner would pass.
- **Manager name check skipped.** The manager global comes from the game's own `mov r11,[rip+X]` in the learning function, which uses it as the knowledge table. The count range (1..60000) and readable-array checks after it are kept, but the class itself is no longer verified.
- **Fallback infos pattern replaced, not added.** The primary pattern (`49 83 C0 08 74 ?? 41 0F B7 38`) is untouched. Only the second form is replaced by the 2.07 one (`lea rax,[r8+8]; test rax,rax; je; mov r9d,0FFFFh`). A build that needed the old fallback form would now fail that check. The patch is meant for 2.07 only anyway.
- **Error path removed.** The `"... is not there"` log branch at `0x5C601` is overwritten and can no longer be reached.
- **Fallback scan still on RTTI.** The periodic class scan in `0x46A40` (every 300 s, `FindVtables` by name) and the RTTI test on its cached list (`0x46CCD`) are left as they are. On 2.07 they find nothing. That is harmless as long as the direct path succeeds.
- **One knowledge entry missing.** 1527 of 1528 were found. Which one is missing, and whether it simply no longer exists in 2.07, was not checked.
- **Helper frame and unwind data.** The helper lives inside the pdata ranges of `0x43780`, which are chained: `[0x4387C,0x43918)` saves rbx, `[0x43918,0x43953)` rsi/rdi, `[0x43953,0x43966)` rbp, `[0x43966,0x43984)` the base frame.
  - It rebuilds the same frame: push r12/r14/r15, `sub rsp,0F0h`, GS cookie at +0xD8, rbp/rsi/rdi/rbx stored in the slots the unwind codes name. It never changes them.
  - During its first 0x3F bytes (its own prologue), unwinding would not match. There are no calls or memory reads in that window.
  - The base entry's handler is `__GSHandlerCheck`. It would only run if an exception passed through the helper's frame, and the guarded reads catch their own faults.

## 3. Go there (`patch_goto.py`)

The log said `[waypoint] the game's destination message was not found: the marker can be moved but not placed`. Function `0x5C320` looked the class up inline (`FindVtables` + slot 2) instead of through `0x45940`.

- **`0x5C358`** (92 bytes, up to `0x5C3B4`): the lookup becomes `[rsp+50h] = exe_base + 0xD69480`, then NOPs falling through. Everything after it is unchanged: the queue pattern scan, global, offsets, post function and flag.

### How the handler was found

Confirmed in game afterwards: "Go there" places the marker. The static evidence alone was weaker than for the lore handler:

- The mod's two checks match **three** functions: the queue pattern within 0x600 of the start, and `80 79 ?? 00 74` at +0x1C of the called function.
- Only `0xD69480` sits in a message-handler table. Its slot `0x5BECEF0` is three entries before the pin-create handler's table. The other two (`0xB75BD0`, `0xB7F680`) are in no table.
- It uses the same queue global `0x70A64F0` and flag byte `+0x1A` that the pins log reports. Its offsets come out as `+0x80` / `+0x138`, post function `0x5C3810`.
- It zeroes and then stores three floats at `+0x258` / `+0x260`, which looks like a destination vector. **Where those floats come from was not traced.**
- **No plain-text message name** confirms it. There was one for the lore handler, there is none here.

### What the log showed after the fix (one session)

```
[waypoint] the game's destination queue: handler +0xD69480, global +0x70A64F0, [+0x80][+0x138], post +0x5C3810
[waypoint] destination -10596.0, -3793.0 posted to the game's own queue (...)
[waypoint] the game put the marker at -10596.0, -3793.0 (icon ..., 438 ms after posting)
[waypoint] ClientSelfContentsMiscActorComponent@pa@@ ...: destination written
```

No line for `ServerContentsMiscActorComponent`, as expected (see below).

### Still on RTTI along this path (not blocking)

- **Copy classification in `0x4EBB0`.** The "move the marker by its copies" fallback uses `0x128EE0` (RTTI name) to tell which object holds each copy. On 2.07 every copy is unidentified. They are still collected and moved (the unknown-container branch goes to the same append). Only the log label is lost, and so is the address of `ServerContentsMiscActorComponent` (`0x2E4F10`), which is never set.
- **Who uses `0x2E4F10`.** It is used only by `0x5F850` (the `[watch]` tool) and `0x685D0` (diagnostic line, see section 1).
- **Map icon class.** `UIGamePlayControlCommon_MiniMapIcon@uiCommonScript` still resolves by name on 2.07 (`[waypoint] map icon class vtable at +0x5C61A48`).

## 3b. Damiane / Oongka (`patch_hero.py` or `patch_hero_experimental.py`), not yet tested in game

Players reported no pins (and no ticking of picked-up items) on the secondary heroes. Cause, from the code:

- **Own actor vs controlled hero.** The tick function `0x58B70` takes the controlled hero from `0x12AF40`. If its character key (`[actor+0x60]`) has high byte `0xA0`, it uses it. Otherwise it asks `0x45B80` for "the player's own actor" and uses the controlled hero only if that returns 0.
- **Why `0x45B80` returns 0 on 2.07.** It first needs the companions handler (`0x5C0F0`, `TrocTrMercenaryDataListAck`, broken) and then scans `ClientMercenaryClanActorComponent` by RTTI name. So on 2.07 everything (pins component, knowledge, inventory) is read from Damiane / Oongka, who do not hold those components.
- **The pins finder as rewritten by the community patch** reads the component from the controlled hero only.

Two alternative fixes. The scripts refuse to combine them.

- **`patch_hero.py`, Echiryuutei's "Standalone v2" method.** Rewrites `0x43780` (268 bytes, same frame and unwind slots as the original, ends before `0x43890`):
  - try the controlled hero;
  - if `[[[actor+0x68]+0x168]+8] != actor`, try once `[[[ [0x34D350] +0] +0x10] +0x50]` (the primary hero), through `0x127790`.
  - Only the pins change. The `+0x50` slot is from Echiryuutei's notes, not derived by us.
- **`patch_hero_experimental.py`, own-actor method (experimental).** Restores `0x45B80` instead.
  - Its body (`0x45B9E`..`0x45C70`) becomes: keep `call 0x5C0F0`; candidate = the same `+0x50` chain; accept it if the key's high byte is `0xA0` (the tick function's own test); else return `0x12AF40()`.
  - Because the tick function only calls `0x45B80` for a non-`0xA0` hero and falls back to the controlled hero on 0, returning the controlled hero there changes nothing.
  - The pins finder's `call 0x12AF40` (at `0x437E8`) is pointed at `0x45B80`.
  - Meant to restore the 2.06 behaviour for everything that uses the own actor, not only pins: the tick's chosen actor feeds knowledge (`0x56AF0`) and bags / storages (`0x55150`, `0x12BE60`). Whether items picked up by Damiane / Oongka then tick at once depends on whose bag the game puts them in; not checked. A wrong `+0x50` fails the key test and leaves 2.07 behaviour as it is.

## 4. RTTI dependencies left in v1.3.10

Every function that calls one of the RTTI helpers (`0x128D70`, `0x128EE0`, `0x127DB0`, `0x45940`) or the component finder `0x43780`:

| Function | Uses | Feature | State on 2.07 after these fixes |
|---|---|---|---|
| `0x12A5D0` | `.?AVClientActorManager@pa@@` | `[mgr]`, `[worn]` world objects / worn gear from memory | Broken (`vtables: 0`). Worn gear ticks from the save only. Master Looter 1.6.71 finds this class without RTTI through a function in vtable slot 3 (`kSig_VtActorMgr` in its `signatures.h`). |
| `0x5C0F0` | `TrocTrMercenaryDataListAck` handler | `[pets]` companions from memory | Broken. Companions tick from the save only. |
| `0x54C20` | companions component class check | `[pets]` | Same path as above. |
| `0x45B80` | `.?AVClientMercenaryClanActorComponent@pa@@` | `[player]` the player's own actor when another hero is controlled | Broken (always 0). Replaced by `patch_hero_experimental.py`; see section 3b. |
| `0x42470`, `0x46A00`, `0x468B0` | `ClientSelfQuestActorComponent`, `MissionStateData` | `[abyss]` missions from memory | Broken (`no ClientSelfQuestActorComponent on the player`). Challenges tick from the save. |
| `0x12AAD0`, `0x12AE00` | `RttiName` | not identified | Unknown. |
| `0x4EBB0`, `0x4F660`, `0x5F850` | `RttiName2` | Go there copies, `[watch]` | Degraded, see section 3. |
| `0x685D0` | `0x43780` with Client/Server misc | Go there diagnostic line | Server side always 0. |
| `0x5CFF0`, `0x638C0` | `uiCommonScript` classes | map icon, world map | Still resolve on 2.07. |
| `0x46A40`, `0x46D40`, `0x5C5D0` | knowledge | Lore | Fixed (section 2). |
| `0x5C320` | destination handler | Go there | Fixed, confirmed in game (section 3). |
| `0x5C9D0`, `0x5FF20` | pin handlers, misc component | Pins | Fixed by the community patch. |

## 5. Other observations

- **Running the pins script again after the other fixes.** `patch_crimson_collection.py` treats the lore helper inside `0x43780`'s tail as foreign bytes. It rebuilds from its `.bak` (pins only) with the message *"Mod was patched before (other game build?)"*, which is misleading here. `patch_all.py` re-applies everything afterwards, and the end result is byte-identical.
- **One odd session launched through DMM.** It logged `DLL_PROCESS_DETACH` 0.3 s after start: the `[fault] ... this session` line, which `DllMain` reason 0 → `0x86F0` writes. The same process (same pid) kept logging map, menu and pin lines. But the whole late-start block (`Creature table loaded`, `[sig]`, `[table]`, `[lore]`, `[pets]`) never appeared in that session. An earlier DMM session and a later Steam launch (with `DmmRuntime.asi` listed among plugins) were normal. Cause unknown. The plugin being loaded twice is one possibility, not verified.
- **Not related to 2.07.** The crash when opening the inventory after tracking an item, reported in the Posts tab since early December (mostly controller users), was not investigated. No crash log was available.
