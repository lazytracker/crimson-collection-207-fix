#!/usr/bin/env python3
"""
Second-hero fix for CrimsonCollection.asi v1.3.10 on Crimson Desert 2.07.x
(Damiane / Oongka: no pins, nothing ticked). Apply after patch_crimson_collection.py;
independent of patch_lore.py and patch_goto.py.

Usage: python patch_hero_experimental.py <CrimsonCollection.asi> [--dry-run]

Why: the mod works on "the player's own actor". When another hero is controlled it
asked 0x45B80 for the own actor, which found it through the companions component
by RTTI name (gone in 2.07) and so returned 0: the mod then used the controlled
hero, who has no ClientSelfContentsMiscActorComponent (pins) and no own records.

What it changes:
  1. 0x45B9E  body of 0x45B80 (own actor). New logic:
        own = [[[ [0x34D350] +0] +0x10] +0x50]      (guarded reads, 0x127790)
        if (dword [own+0x60] >> 24) == 0xA0          (the mod's own "player's actor"
            return own                                test, see 0x58CBF)
        return 0x12AF40()                            (the controlled hero, as before)
     The +0x50 slot comes from Echiryuutei's Standalone v2 notes (Nexus, 14 Dec 2026).
     If it is wrong on some build, the 0xA0 test fails and nothing changes.
  2. 0x437E8  the pins component finder (rewritten by the pins patch) asks
     0x45B80 instead of 0x12AF40 for the actor, so the component is read from
     the hero that holds it.
Standard library only.
"""
import os, shutil, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import patch_crimson_collection as C
except ImportError:
    print("patch_crimson_collection.py was not found next to this script.\n"
          "It comes with this repo: keep all the scripts in one folder.")
    sys.exit(1)

H = C.H
FN_OWN       = 0x45B80
SITE_OWN     = 0x45B9E          # after the original prologue (push rbp/r13, frame, GS cookie)
SITE_OWN_END = 0x45C70          # original "xor eax,eax" -> epilogue at 0x45C72
EPILOGUE     = 0x45C72
ORIG_OWN = (
    "E8 4D 65 01 00 80 3D 87 22 2A 00 00 0F 84 C0 00 00 00 48 8B 0D C9 22 2A 00 45 33 ED "
    "44 89 6D B7 48 85 C9 74 2C 48 8D 55 B7 E8 E4 54 0E 00 84 C0 74 1F 8B 05 B2 22 2A 00 "
    "39 45 B7 75 14 48 8B 0D 9E 22 2A 00 E8 C9 0C 00 00 84 C0 0F 85 9D 02 00 00 4C 89 2D "
    "8A 22 2A 00 44 89 2D 8B 22 2A 00 FF 15 CD 85 19 00 8B 15 83 22 2A 00 85 D2 74 04 3B "
    "C2 78 5F 8D 88 20 4E 00 00 0F 57 C0 85 C9 48 8D 55 0F B8 01 00 00 00 41 B8 04 00 00 "
    "00 0F 45 C1 48 8D 0D 43 B8 1A 00 89 05 51 22 2A 00 0F 11 45 0F 0F 11 45 1F E8 68 21 "
    "0E 00 83 F8 01 7D 3C 44 38 2D A8 97 2E 00 75 1A 48 8D 15 53 B8 1A 00 C6 05 98 97 2E "
    "00 01 48 8D 0D 9D B2 19 00 E8 20 7E FC FF")
FN_PETS_SETUP = 0x5C0F0         # kept: it still sets up the companions handler (once)
G_CONTROLLER  = 0x34D350        # the mod's controller global (used by 0x12AF40)
FN_READPTR    = 0x127790        # u64 readPtr(u64 base, u32 off): guarded, 0 on failure
FN_READ32     = 0x128800        # bool read32(void* addr, u32* out): guarded
FN_PLAYER     = C.FN_PLAYER     # 0x12AF40: controlled hero
SITE_FIND     = 0x437E8         # in the pins patch's 0x43780: call 0x12AF40


def die(m):
    print("\nABORTED: " + m + "\nNothing was written.")
    sys.exit(1)


def build_own():
    items = [
        ("call", FN_PETS_SETUP),
        ("rip_load_rcx", G_CONTROLLER),         # mov rcx,[g]
        H("48 85 C9"), ("jcc", 0x84, "ctrl"),
        H("33 D2"),                             # xor edx,edx
        ("call", FN_READPTR), H("48 85 C0"), ("jcc", 0x84, "ctrl"),
        H("48 8B C8"), H("BA 10 00 00 00"),     # mov rcx,rax ; mov edx,10h
        ("call", FN_READPTR), H("48 85 C0"), ("jcc", 0x84, "ctrl"),
        H("48 8B C8"), H("BA 50 00 00 00"),     # mov rcx,rax ; mov edx,50h
        ("call", FN_READPTR), H("48 85 C0"), ("jcc", 0x84, "ctrl"),
        H("4C 8B E8"),                          # mov r13,rax   (own candidate; r13 saved by prologue)
        H("C7 45 B7 00 00 00 00"),              # mov dword [rbp-49h],0
        H("48 8D 48 60"),                       # lea rcx,[rax+60h]   (character key)
        H("48 8D 55 B7"),                       # lea rdx,[rbp-49h]
        ("call", FN_READ32), H("84 C0"), ("jcc", 0x84, "ctrl"),
        H("8B 45 B7"),                          # mov eax,[rbp-49h]
        H("C1 E8 18"),                          # shr eax,24
        H("3D A0 00 00 00"),                    # cmp eax,0A0h
        ("jcc", 0x85, "ctrl"),
        H("49 8B C5"),                          # mov rax,r13
        ("jmp_abs", EPILOGUE),
        ("L", "ctrl"),
        ("call", FN_PLAYER),                    # rax = controlled hero (or 0)
        ("jmp_abs", EPILOGUE),
    ]
    # expand rip load and absolute jumps into what C.assemble understands
    pc, flat, fix = SITE_OWN, [], []
    sizes = {"call": 5, "jcc": 6, "jmp": 5, "L": 0}
    for it in items:
        if isinstance(it, tuple) and it[0] == "rip_load_rcx":
            flat.append(H("48 8B 0D") + struct.pack("<i", it[1] - (pc + 7))); fix.append((pc - SITE_OWN + 3, it[1], 7)); pc += 7
        elif isinstance(it, tuple) and it[0] == "jmp_abs":
            flat.append(b"\xE9" + struct.pack("<i", it[1] - (pc + 5))); fix.append((pc - SITE_OWN + 1, it[1], 5)); pc += 5
        else:
            flat.append(it)
            pc += len(it) if isinstance(it, bytes) else sizes[it[0]]
    code = C.assemble(SITE_OWN, flat)
    for at, want, ilen in fix:   # re-decode by hand
        got = SITE_OWN + at - (ilen - 4) + ilen + struct.unpack_from("<i", code, at)[0]
        if got != want:
            die(f"displacement at {SITE_OWN + at:#x}: {got:#x} != {want:#x}")
    room = SITE_OWN_END - SITE_OWN
    if len(code) > room:
        die("own-actor code does not fit")
    return code + b"\xCC" * (room - len(code))


def build_find():
    code = b"\xE8" + struct.pack("<i", FN_OWN - (SITE_FIND + 5))
    assert C.rel32_target(code, 1, SITE_FIND) == FN_OWN
    return code


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry = "--dry-run" in sys.argv
    if len(args) != 1:
        print(__doc__); sys.exit(2)
    asi_p = args[0]
    print(f"Reading mod:  {asi_p}")
    asi = C.PE(asi_p)
    d = asi.data
    for rva, s in C.EXPECT_STR.items():
        if d[asi.off(rva):asi.off(rva) + len(s)] != s:
            die("not CrimsonCollection v1.3.10")
    o = asi.off(FN_PLAYER)
    if d[o:o + 13] != H("40 53 48 83 EC 20 48 8B 0D 03 24 22 00"):
        die("0x12AF40 is not the v1.3.10 player function")
    # 0x43780..0x43890 must be exactly the pins patch's component finder
    # (apart from the 5 bytes this script changes): not patch_hero.py's.
    pins = C.build_find_component(H(C.EXPECT[C.FN_FIND_COMP]))[:0x43890 - 0x43780]
    o = asi.off(0x43780)
    cur = bytearray(d[o:o + len(pins)])
    k = SITE_FIND - 0x43780
    cur[k:k + 5] = pins[k:k + 5]
    if bytes(cur) != pins:
        die("0x43780 is not the pins patch's component finder "
            "(run patch_crimson_collection.py first; patch_hero.py must not be applied)")

    orig_find = b"\xE8" + struct.pack("<i", FN_PLAYER - (SITE_FIND + 5))
    patches = [
        (SITE_OWN, H(ORIG_OWN), build_own()),
        (SITE_FIND, orig_find, build_find()),
    ]
    buf = bytearray(d)
    state = []
    for rva, orig, new in patches:
        o = asi.off(rva)
        cur = bytes(buf[o:o + len(new)])
        state.append("done" if cur == new else "orig" if cur == orig else "other")
        if state[-1] == "other":
            print(f"  {rva:#x}: unexpected bytes {cur[:16].hex(' ')}")
    if all(s == "done" for s in state):
        print("\nAlready patched. Nothing to do.")
        return
    if "other" in state:
        die("mod bytes are neither the expected originals nor this patch")
    for rva, orig, new in patches:
        o = asi.off(rva)
        buf[o:o + len(new)] = new
        print(f"  patch {rva:#07x} (file {o:#x}): {len(new)} bytes")
    if dry:
        print("\nDry run OK.")
        return
    bak = asi_p + ".preheroexp.bak"
    if not os.path.exists(bak):
        shutil.copy2(asi_p, bak)
        print(f"  backup: {bak}")
    tmp = asi_p + ".tmp"
    with open(tmp, "wb") as f:
        f.write(buf)
    os.replace(tmp, asi_p)
    print(f"\nPatched {asi_p}")


if __name__ == "__main__":
    main()
