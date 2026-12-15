#!/usr/bin/env python3
"""
Pins on Damiane / Oongka, Echiryuutei's "Standalone v2" method
(Nexus comment, 14 Dec 2026), for CrimsonCollection.asi v1.3.10 on Crimson Desert 2.07.x.
Apply after patch_crimson_collection.py. Do not combine with patch_hero_experimental.py (the other method).

Usage: python patch_hero.py <CrimsonCollection.asi> [--dry-run]

Secondary heroes do not hold a ClientSelfContentsMiscActorComponent; the game keeps it
on the primary actor. The pins patch read it from the controlled hero only. This
rewrites the component finder at 0x43780 (as left by the pins patch) to:
    1. actor = 0x12AF40()  (controlled hero)
    2. comp = [[actor+0x68]+0x168]; accept if [comp+8] == actor
    3. otherwise, once: actor = [[[ [0x34D350] +0] +0x10] +0x50]  (primary hero), go to 2
All reads go through the mod's guarded reader 0x127790 (u64 readPtr(base, off)).
Only the pins' component lookup changes; everything else still uses the controlled hero.

The new function keeps the frame of the original 0x43780 (push r12/r14/r15,
sub rsp,0F0h, GS cookie at +0D8h, rbp/rsi/rdi/rbx stored in the slots its chained
unwind data names) and ends before 0x43890, where patch_lore.py puts its helper.
Standard library only.
"""
import os, shutil, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import patch_crimson_collection as C
except ImportError:
    print("patch_crimson_collection.py was not found next to this script.")
    sys.exit(1)

H = C.H
FN = C.FN_FIND_COMP            # 0x43780
FN_END = 0x43890               # patch_lore.py's helper starts here
FN_PLAYER = C.FN_PLAYER        # 0x12AF40
FN_READPTR = 0x127790
FN_CHECKCOOKIE = C.FN_CHECKCOOKIE
GS_COOKIE = 0x2E2DC0
G_CONTROLLER = 0x34D350


def die(m):
    print("\nABORTED: " + m + "\nNothing was written.")
    sys.exit(1)


def assemble(base, items):
    """bytes | (call,t) | (jcc,cc,L) rel32 | (jcc8,cc,L) | (jmp8,L) | (riprax|riprcx,t) | (L,name)"""
    size = {"call": 5, "jcc": 6, "jcc8": 2, "jmp8": 2, "riprax": 7, "riprcx": 7, "L": 0}
    lab, pc = {}, base
    for it in items:
        if isinstance(it, tuple) and it[0] == "L":
            lab[it[1]] = pc
        pc += len(it) if isinstance(it, bytes) else size[it[0]]
    out, pc = bytearray(), base
    for it in items:
        if isinstance(it, bytes):
            out += it; pc += len(it); continue
        k = it[0]
        if k == "call":
            out += b"\xE8" + struct.pack("<i", it[1] - (pc + 5))
        elif k == "jcc":
            out += bytes([0x0F, it[1]]) + struct.pack("<i", lab[it[2]] - (pc + 6))
        elif k in ("jcc8", "jmp8"):
            tgt = lab[it[2] if k == "jcc8" else it[1]]
            d = tgt - (pc + 2)
            if not -128 <= d <= 127:
                die(f"short jump out of range at {pc:#x}")
            out += bytes([(it[1] - 0x10) if k == "jcc8" else 0xEB, d & 0xFF])
        elif k in ("riprax", "riprcx"):
            out += H("48 8B 05" if k == "riprax" else "48 8B 0D") + struct.pack("<i", it[1] - (pc + 7))
        pc += size[k]
    return bytes(out), lab


JZ, JNZ = 0x84, 0x85   # jcc8 uses cc-0x10 -> 74 / 75


def build():
    RP = FN_READPTR
    items = [
        H("41 54 41 56 41 57"),              # push r12/r14/r15
        H("48 81 EC F0 00 00 00"),           # sub rsp,0F0h
        ("riprax", GS_COOKIE),               # mov rax,[__security_cookie]
        H("48 33 C4"),                       # xor rax,rsp
        H("48 89 84 24 D8 00 00 00"),        # mov [rsp+0D8h],rax
        H("48 89 AC 24 28 01 00 00"),        # mov [rsp+128h],rbp   (slots named by the
        H("48 89 B4 24 E8 00 00 00"),        # mov [rsp+0E8h],rsi    chained unwind data;
        H("48 89 BC 24 E0 00 00 00"),        # mov [rsp+0E0h],rdi    never changed here)
        H("48 89 9C 24 20 01 00 00"),        # mov [rsp+120h],rbx
        H("4C 8B F2"),                       # mov r14,rdx   cacheOut
        H("48 85 C9"), ("jcc", JZ, "fail"),
        H("81 79 04") + b"Clie", ("jcc", JNZ, "fail"),
        H("81 79 0E") + b"Cont", ("jcc", JNZ, "fail"),
        H("45 33 FF"),                       # xor r15d,r15d  (second try not used yet)
        ("call", FN_PLAYER),                 # rax = controlled hero
        ("L", "try"),
        H("4C 8B E0"),                       # mov r12,rax   actor
        H("48 85 C0"), ("jcc8", JZ, "next"),
        H("48 8B C8"), H("BA 68 00 00 00"), ("call", RP),     # [actor+68h]
        H("48 8B C8"), H("BA 68 01 00 00"), ("call", RP),     # [..+168h] = comp
        H("48 85 C0"), ("jcc8", JZ, "next"),
        H("48 89 44 24 30"),                 # mov [rsp+30h],rax
        H("48 8B C8"), H("BA 08 00 00 00"), ("call", RP),     # [comp+8] = owner
        H("49 3B C4"), ("jcc8", JNZ, "next"),                 # owner == actor ?
        H("48 8B 44 24 30"),                 # mov rax,comp
        ("jmp8", "store"),
        ("L", "next"),
        H("45 85 FF"), ("jcc8", JNZ, "fail"),                 # already tried the primary
        H("41 FF C7"),                       # inc r15d
        ("riprcx", G_CONTROLLER),            # mov rcx,[g]
        H("33 D2"), ("call", RP),                             # [g+0]
        H("48 8B C8"), H("BA 10 00 00 00"), ("call", RP),     # [..+10h]
        H("48 8B C8"), H("BA 50 00 00 00"), ("call", RP),     # [..+50h] = primary hero
        ("jmp8", "try"),
        ("L", "fail"),
        H("33 C0"),                          # xor eax,eax
        ("L", "store"),
        H("4D 85 F6"), ("jcc8", JZ, "done"), # if (cacheOut) *cacheOut = rax
        H("49 89 06"),
        ("L", "done"),
        H("48 8B 8C 24 D8 00 00 00"),        # mov rcx,[rsp+0D8h]
        H("48 33 CC"),                       # xor rcx,rsp
        ("call", FN_CHECKCOOKIE),            # keeps rax
        H("48 81 C4 F0 00 00 00"),           # add rsp,0F0h
        H("41 5F 41 5E 41 5C C3"),           # pop r15/r14/r12; ret
    ]
    code, lab = assemble(FN, items)
    room = FN_END - FN
    if len(code) > room:
        die(f"new function is {len(code)} bytes, room is {room}")
    return code + b"\xCC" * (room - len(code)), len(code)


def verify(code):
    """Re-decode call targets and rip loads independently of the assembler."""
    want_calls = {FN_PLAYER, FN_READPTR, FN_CHECKCOOKIE}
    i, seen_rip = 0, set()
    n = len(code)
    # walk the known instruction stream by re-building it: decode E8 only at
    # positions the assembler emitted (they are the only E8 opcodes produced)
    for i in range(n - 4):
        if code[i] == 0xE8:
            t = FN + i + 5 + struct.unpack_from("<i", code, i + 1)[0]
            if t in want_calls:
                continue
        if code[i:i + 3] in (H("48 8B 05"), H("48 8B 0D")):
            t = FN + i + 7 + struct.unpack_from("<i", code, i + 3)[0]
            if t in (GS_COOKIE, G_CONTROLLER):
                seen_rip.add(t)
    if seen_rip != {GS_COOKIE, G_CONTROLLER}:
        die("rip-relative loads do not resolve")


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
    new, used = build()
    verify(new[:used])
    pins = C.build_find_component(H(C.EXPECT[C.FN_FIND_COMP]))[:FN_END - FN]
    o = asi.off(FN)
    cur = bytes(d[o:o + len(new)])
    if cur == new:
        print("\nAlready patched. Nothing to do.")
        return
    if cur != pins:
        die("0x43780 is not the pins patch's component finder "
            "(run patch_crimson_collection.py first; patch_hero_experimental.py must not be applied)")
    buf = bytearray(d)
    buf[o:o + len(new)] = new
    print(f"  patch {FN:#07x} (file {o:#x}): {used} bytes of code, {len(new) - used} int3")
    if dry:
        print("\nDry run OK.")
        return
    bak = asi_p + ".prehero.bak"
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
