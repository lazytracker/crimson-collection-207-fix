#!/usr/bin/env python3
"""
"Go there" fix for CrimsonCollection.asi v1.3.10 on Crimson Desert 2.07.x.
Independent of patch_lore.py; apply after patch_crimson_collection.py or not,
in any order.

Usage: python patch_goto.py <CrimsonDesert.exe> <CrimsonCollection.asi> [--dry-run]

The mod found the game's TrocTrUpdateSelfDestinationAck handler by its RTTI class
name (gone in 2.07), took slot 2 of its table and read the destination queue out
of it. This patch replaces that lookup (0x5C358..0x5C3B4) with
    [rsp+50h] = exe_base + handler RVA
where the handler is found in the exe by the mod's own checks (queue pattern
inside the handler, "80 79 ?? 00 74" at +0x1C of the function it calls) plus:
the function sits in a message-handler table. Everything after (the scan inside
the handler, the queue global, its offsets and the post function) is the mod's
own code, unchanged. Standard library only.
"""
import os, shutil, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import patch_crimson_collection as C  # PE, rx, assemble, H, primary_function, vtable_slots
except ImportError:
    print("patch_crimson_collection.py was not found next to this script.\n"
          "Download it from https://github.com/GauthierPLM/crimson-collection-patcher\n"
          "and put it in this folder.")
    sys.exit(1)

H = C.H
SITE, SITE_END = 0x5C358, 0x5C3B4
ORIG = ("41 B8 04 00 00 00 4C 89 7C 24 50 48 8D 54 24 58 48 8D 0D 11 14 19 00 "
        "0F 11 44 24 58 0F 11 44 24 68 E8 32 BA 0C 00 83 F8 01 0F 8C 22 02 00 00 "
        "48 8B 4C 24 58 48 8D 54 24 50 48 83 C1 10 E8 96 C4 0C 00 84 C0 0F 84 07 "
        "02 00 00 48 8B 4C 24 50 E8 C4 BE 0C 00 84 C0 0F 84 F5 01 00 00")
STR_RVA = 0x1ED780
STR = b".?AVTrocTrUpdateSelfDestinationAck@pa@@"
P_QUEUE = "48 8B 05 ?? ?? ?? ?? 48 8B 88 ?? ?? ?? ?? 48 8D 55 ?? 48 8B 89 ?? ?? ?? ?? E8"
P_CALLEE = "80 79 ?? 00 74"


def die(m):
    print("\nABORTED: " + m + "\nNothing was written.")
    sys.exit(1)


def find_handler(exe):
    d = exe.data
    p, q = C.rx(P_QUEUE), C.rx(P_CALLEE)
    funcs = exe.runtime_functions()
    starts = [f[0] for f in funcs]
    found = {}
    for _, va, vsz, raw, rsz, _ in exe.exec_secs():
        for m in p.finditer(d, raw, raw + min(vsz, rsz)):
            o = m.start()
            site = exe.rva(o)
            call = o + 0x19
            tgt = exe.rva(call) + 5 + struct.unpack_from("<i", d, call + 1)[0]
            try:
                to = exe.off(tgt)
            except ValueError:
                continue
            if not q.match(d, to + 0x1C):
                continue
            fn = C.primary_function(exe, funcs, starts, site)
            if fn is None or site - fn >= 0x600:
                continue
            if not C.vtable_slots(exe, fn):      # not a message handler
                continue
            glob = site + 7 + struct.unpack_from("<i", d, o + 3)[0]
            found[fn] = (site, tgt, glob)
    if len(found) != 1:
        die(f"destination handler: expected exactly 1, found {len(found)} "
            f"({[hex(f) for f in found]})")
    fn, (site, tgt, glob) = found.popitem()
    print(f"  destination handler {fn:#x} (queue at {site:#x}, global {glob:#x}, post {tgt:#x})")
    return fn


def build(game_rva):
    code = C.assemble(SITE, [
        ("call", C.FN_MODULE_INFO),                  # rax = &moduleInfo
        H("48 8B 00"),                               # mov rax,[rax]    ; exe base
        H("48 05") + struct.pack("<I", game_rva),    # add rax, handler
        H("48 89 44 24 50"),                         # mov [rsp+50h],rax ; as the lookup left it
    ])
    return code + b"\x90" * (SITE_END - SITE - len(code))   # fall through to 0x5C3B4


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry = "--dry-run" in sys.argv
    if len(args) != 2:
        print(__doc__); sys.exit(2)
    exe_p, asi_p = args
    print(f"Reading game: {exe_p}")
    fn = find_handler(C.PE(exe_p))
    if fn > 0x7FFFFFFF:
        die("handler RVA out of imm32 range")
    print(f"Reading mod:  {asi_p}")
    asi = C.PE(asi_p)
    d = asi.data
    for rva, s in list(C.EXPECT_STR.items()) + [(STR_RVA, STR)]:
        if d[asi.off(rva):asi.off(rva) + len(s)] != s:
            die("not CrimsonCollection v1.3.10")
    new = build(fn)
    o = asi.off(SITE)
    cur = bytes(d[o:o + len(new)])
    if cur == new:
        print("\nAlready patched. Nothing to do.")
        return
    if cur != H(ORIG):
        die("bytes at 0x5C358 are neither the original nor this patch")
    buf = bytearray(d)
    buf[o:o + len(new)] = new
    assert buf[o] == 0xE8 and C.rel32_target(buf, o + 1, SITE - o) == C.FN_MODULE_INFO
    assert struct.unpack_from("<I", buf, o + 10)[0] == fn
    print(f"  patch {SITE:#07x} (file {o:#x}): {len(new)} bytes")
    if dry:
        print("\nDry run OK.")
        return
    bak = asi_p + ".pregoto.bak"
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
