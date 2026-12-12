#!/usr/bin/env python3
"""
Lore (knowledge) fix for CrimsonCollection.asi v1.3.10 on Crimson Desert 2.07.x.
Apply AFTER patch_crimson_collection.py (the community pins patch).

Usage: python patch_lore.py <CrimsonDesert.exe> <CrimsonCollection.asi> [--dry-run]

What it changes in the .asi:
  1. 0x5C5F4  knowledge setup: the RTTI lookup of the TrocTrLearnKnowledgeListAck
              handler is replaced by exe_base + handler RVA found in the exe.
  2. 0x46AC0  knowledge component check: RTTI name compare replaced by a call to a
              helper that checks [[comp+8]+0x68] == the object comp was read from
              (the same relation the mod's own fallback scan uses).
  3. 0x43890  the helper, in the int3 tail left by the pins patch at 0x43780.
              Same frame as the original function there, so its unwind data
              stays true.
  4. 0x1EFFF8 the 2.07 shape of the "infos" check in the learning function.
  5. 0x46DCC  knowledge reader: the RTTI test that the manager's class name holds
              "KnowledgeInfoManager" is skipped. The manager comes from the game's
              own mov r11,[rip+X] in the learning function; the count (1..60000)
              and the readable array checks that follow stay.
Standard library only.
"""
import os, re, shutil, struct, sys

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
FN_MODULE_INFO = C.FN_MODULE_INFO      # 0x1281B0
FN_SAFE_READ64 = C.FN_SAFE_READ64      # 0x128830
FN_CHECKCOOKIE = C.FN_CHECKCOOKIE      # 0x19CCE0
GS_COOKIE      = 0x2E2DC0              # __security_cookie (used by 0x43780's prologue)

SITE_HANDLER   = 0x5C5F4               # call 0x45940 ... jne 0x5C61E
SITE_HANDLER_END = 0x5C61E
ORIG_HANDLER   = ("E8 47 93 FE FF 4C 8B E8 48 85 C0 75 1D 48 8D 15 18 38 19 00 "
                  "48 8D 0D F9 48 18 00 E8 7C 14 FB FF 4C 8B 6C 24 60 48 83 C4 78 C3")
SITE_COMP      = 0x46AC0               # call 0x128D70 ... jne 0x46AE7
SITE_COMP_END  = 0x46ADD
ORIG_COMP      = ("E8 AB 22 0E 00 48 85 C0 74 1D 48 8D 15 F7 97 1A 00 48 8B C8 "
                  "E8 B7 A9 18 00 85 C0 75 0A")
HELPER         = 0x43890
HELPER_END     = 0x43984
SITE_MGR       = 0x46DCC               # call 0x128D70 ... je 0x47110 ; jmp to 0x46DF5
SITE_MGR_END   = 0x46DF5
ORIG_MGR       = ("E8 9F 1F 0E 00 48 8B D8 48 85 C0 0F 84 33 03 00 00 48 8D 15 CC 93 1A 00 "
                  "48 8B C8 E8 E4 C0 15 00 48 85 C0 0F 84 1B 03 00 00")
PAT_STR        = 0x1EFFF8
ORIG_PAT       = b"49 8D 78 08 48 85 FF 74 ?? 0F B7 3F"
NEW_PAT        = b"49 8D 40 08 48 85 C0 74 ?? 41 B9 FF"   # lea rax,[r8+8]; test; je; mov r9d,0FFFFh

# the mod's own shape checks (strings in the .asi), plus NEW_PAT
P_HANDLER = "48 8B 40 68 48 8B 88 ?? ?? ?? ?? 48 85 C9"
P_CALL    = "44 0F B6 45 ?? 48 8D 55 ?? E8 ?? ?? ?? ??"
P_MGR     = "4C 8B 1D ?? ?? ?? ?? 41 83 7B ?? 00 74 ?? 41 8B 4B ??"
P_CNT32   = "49 8B 83 ?? ?? 00 00 4C 8B 04 C8 45 39 48 04"
P_CNT8    = "49 8B 43 ?? 4C 8B 04 C8 45 39 48 04"
P_LEARNED = "48 8D 0C 40 4C 8D 2C CD 00 00 00 00 48 8B 85 ?? ?? ?? ?? 48 8B 40 ?? 42 83 3C 28"


def die(m):
    print("\nABORTED: " + m + "\nNothing was written.")
    sys.exit(1)


def find_handler(exe):
    d = exe.data
    funcs = exe.runtime_functions()
    starts = [f[0] for f in funcs]
    p1, p2 = C.rx(P_HANDLER), C.rx(P_CALL)
    found = set()
    for _, va, vsz, raw, rsz, _ in exe.exec_secs():
        for m in p1.finditer(d, raw, raw + min(vsz, rsz)):
            site = exe.rva(m.start())
            fn = C.primary_function(exe, funcs, starts, site)
            if fn is None or site - fn >= 0x800:
                continue
            m2 = p2.search(d, m.start(), m.start() + 0x80 + 14)
            if not m2:
                continue
            call = m2.start() + 9
            learn = exe.rva(call) + 5 + struct.unpack_from("<i", d, call + 1)[0]
            try:
                lo = exe.off(learn)
            except ValueError:
                continue
            w4, w6 = (lo, lo + 0x400), (lo, lo + 0x600)
            ok = (C.rx(P_MGR).search(d, *w4)
                  and (C.rx(P_CNT32).search(d, *w4) or C.rx(P_CNT8).search(d, *w4))
                  and C.rx(NEW_PAT.decode()).search(d, *w4)
                  and C.rx(P_LEARNED).search(d, *w6))
            if ok:
                comp_off = struct.unpack_from("<I", d, m.start() + 7)[0]
                found.add((fn, site, learn, comp_off))
    if len(found) != 1:
        die(f"knowledge handler: expected exactly 1 candidate, found {len(found)} "
            f"({[tuple(hex(x) for x in f) for f in found]})")
    fn, site, learn, comp_off = found.pop()
    slots = C.vtable_slots(exe, fn)
    if not slots:
        die(f"handler candidate {fn:#x} is not in any handler table")
    if not (0 < comp_off < 0x1000 and comp_off % 8 == 0):
        die(f"component offset {comp_off:#x} out of range")
    print(f"  knowledge handler {fn:#x} (table slot {', '.join(hex(s) for s in slots)}), "
          f"learning fn {learn:#x}, component at actor[+0x68]+{comp_off:#x}")
    return fn


def build_handler_patch(game_rva):
    code = C.assemble(SITE_HANDLER, [
        ("call", FN_MODULE_INFO),               # rax = &moduleInfo
        H("48 8B 00"),                          # mov rax,[rax]   ; exe base
        H("48 05") + struct.pack("<I", game_rva),  # add rax, handler_rva
        H("4C 8B E8"),                          # mov r13,rax     ; as after the lookup
    ])
    room = SITE_HANDLER_END - SITE_HANDLER
    return code + b"\x90" * (room - len(code))  # fall through to 0x5C61E (found path)


def build_comp_patch_abs():
    pc = SITE_COMP
    out = bytearray()
    out += H("48 8B 54 24 38"); pc += 5
    out += b"\xE8" + struct.pack("<i", HELPER - (pc + 5)); pc += 5
    out += H("84 C0"); pc += 2
    out += H("0F 84") + struct.pack("<i", 0x46AE7 - (pc + 6)); pc += 6
    room = SITE_COMP_END - SITE_COMP
    out += b"\x90" * (room - len(out))         # fall through to 0x46ADD (accepted)
    # re-decode both displacements independently
    if C.rel32_target(out, 6, SITE_COMP) != HELPER:
        die("helper call displacement")
    if C.rel32_target(out, 14, SITE_COMP) != 0x46AE7:
        die("je displacement")
    return bytes(out)


def build_mgr_patch():
    room = SITE_MGR_END - SITE_MGR
    code = bytes([0xEB, room - 2])          # jmp short 0x46DF5
    if SITE_MGR + 2 + code[1] != SITE_MGR_END:
        die("mgr jmp displacement")
    return code + b"\x90" * (room - 2)


def build_helper():
    # bool helper(rcx = comp, rdx = obj) : [[comp+8]+0x68] == obj
    # Frame = 0x43780's frame (push r12/r14/r15, sub rsp,0F0h, cookie at +0D8h,
    # rbp/rsi/rdi/rbx in the slots its chained unwind data names). Nothing is
    # changed in rbp/rsi/rdi/rbx; they are stored only so a stack walk is right.
    items = [
        H("41 54 41 56 41 57"),                 # push r12 / r14 / r15
        H("48 81 EC F0 00 00 00"),              # sub rsp,0F0h
        ("rip_load_rax", GS_COOKIE),            # mov rax,[__security_cookie]
        H("48 33 C4"),                          # xor rax,rsp
        H("48 89 84 24 D8 00 00 00"),           # mov [rsp+0D8h],rax
        H("48 89 AC 24 28 01 00 00"),           # mov [rsp+128h],rbp
        H("48 89 B4 24 E8 00 00 00"),           # mov [rsp+0E8h],rsi
        H("48 89 BC 24 E0 00 00 00"),           # mov [rsp+0E0h],rdi
        H("48 89 9C 24 20 01 00 00"),           # mov [rsp+120h],rbx
        H("4C 8B E2"),                          # mov r12,rdx      ; obj
        H("48 85 C9"), ("jcc", 0x84, "fail"),   # comp != 0
        H("48 83 C1 08"),                       # add rcx,8
        H("48 8D 54 24 30"),                    # lea rdx,[rsp+30h]
        ("call", FN_SAFE_READ64), H("84 C0"), ("jcc", 0x84, "fail"),
        H("48 8B 4C 24 30"),                    # mov rcx,[rsp+30h] ; owner
        H("48 85 C9"), ("jcc", 0x84, "fail"),
        H("48 83 C1 68"),                       # add rcx,68h
        H("48 8D 54 24 38"),                    # lea rdx,[rsp+38h]
        ("call", FN_SAFE_READ64), H("84 C0"), ("jcc", 0x84, "fail"),
        H("4C 39 64 24 38"),                    # cmp [rsp+38h],r12
        ("jcc", 0x85, "fail"),
        H("B0 01"),                             # mov al,1
        ("jmp", "done"),
        ("L", "fail"),
        H("33 C0"),                             # xor eax,eax
        ("L", "done"),
        H("48 8B 8C 24 D8 00 00 00"),           # mov rcx,[rsp+0D8h]
        H("48 33 CC"),                          # xor rcx,rsp
        ("call", FN_CHECKCOOKIE),               # keeps rax
        H("48 81 C4 F0 00 00 00"),              # add rsp,0F0h
        H("41 5F 41 5E 41 5C C3"),              # pop r15/r14/r12; ret
    ]
    # expand the rip-relative load (7 bytes) by position
    pc, flat = HELPER, []
    sizes = {"call": 5, "jcc": 6, "jmp": 5, "L": 0}
    for it in items:
        if isinstance(it, tuple) and it[0] == "rip_load_rax":
            disp = it[1] - (pc + 7)
            flat.append(H("48 8B 05") + struct.pack("<i", disp))
            pc += 7
        else:
            flat.append(it)
            pc += len(it) if isinstance(it, bytes) else sizes[it[0]]
    code = C.assemble(HELPER, flat)
    room = HELPER_END - HELPER
    if len(code) > room:
        die("helper does not fit")
    # verify the cookie load
    o = 13
    if code[o:o + 3] != H("48 8B 05") or HELPER + o + 7 + struct.unpack_from("<i", code, o + 3)[0] != GS_COOKIE:
        die("cookie displacement")
    return code + b"\xCC" * (room - len(code))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry = "--dry-run" in sys.argv
    if len(args) != 2:
        print(__doc__); sys.exit(2)
    exe_p, asi_p = args
    print(f"Reading game: {exe_p}")
    exe = C.PE(exe_p)
    handler = find_handler(exe)
    if handler > 0x7FFFFFFF:
        die("handler RVA out of imm32 range")

    print(f"Reading mod:  {asi_p}")
    asi = C.PE(asi_p)
    d = asi.data
    for rva, s in C.EXPECT_STR.items():
        if d[asi.off(rva):asi.off(rva) + len(s)] != s:
            die("not CrimsonCollection v1.3.10")
    s = b".?AVTrocTrLearnKnowledgeListAck@pa@@"
    if d[asi.off(0x1EFDF8):asi.off(0x1EFDF8) + len(s)] != s:
        die("not CrimsonCollection v1.3.10 (knowledge string)")
    # pins patch must be in: 0x43780 rewritten, tail free
    o = asi.off(0x43780)
    if d[o + 0x1F:o + 0x1F + 8] != H("48 89 AC 24 28 01 00 00"):
        die("run patch_crimson_collection.py first (pins patch not found)")

    patches = [
        (SITE_HANDLER, H(ORIG_HANDLER), build_handler_patch(handler)),
        (SITE_COMP, H(ORIG_COMP), build_comp_patch_abs()),
        (HELPER, b"\xCC" * (HELPER_END - HELPER), build_helper()),
        (PAT_STR, ORIG_PAT, NEW_PAT),
        (SITE_MGR, H(ORIG_MGR), build_mgr_patch()),
    ]
    buf = bytearray(d)
    state = []
    for rva, orig, new in patches:
        o = asi.off(rva)
        cur = bytes(buf[o:o + len(new)])
        if cur == new:
            state.append("done")
        elif cur == orig[:len(new)] and len(orig) == len(new):
            state.append("orig")
        else:
            state.append("other")
            print(f"  {rva:#x}: unexpected bytes {cur[:16].hex(' ')}")
    if all(x == "done" for x in state):
        print("\nAlready patched. Nothing to do.")
        return
    if "other" in state:
        die("mod bytes are neither the expected originals nor this patch")
    for rva, orig, new in patches:
        o = asi.off(rva)
        buf[o:o + len(new)] = new
        print(f"  patch {rva:#07x} (file {o:#x}): {len(new)} bytes")
    if len(buf) != len(d):
        die("size changed")
    if dry:
        print("\nDry run OK.")
        return
    bak = asi_p + ".prelore.bak"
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
