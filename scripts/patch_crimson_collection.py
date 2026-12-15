#!/usr/bin/env python3
"""
Local compatibility patch: CrimsonCollection.asi v1.3.10  ->  Crimson Desert 2.07.x
(RTTI class names were stripped from the game in 2.07, which broke three lookups.)

Usage:
    python patch_crimson_collection.py              # check + patch (makes .bak first)
    python patch_crimson_collection.py --dry-run    # check only, write nothing
    python patch_crimson_collection.py --restore    # put the .bak back
    python patch_crimson_collection.py --reconfigure  # ask for the paths again

On first run the paths are asked once and saved to patch_config.json next to
this script. Standard library only.
"""
import argparse, json, os, re, shutil, struct, sys, bisect

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "patch_config.json")
EXE_NAME = "CrimsonDesert.exe"
ASI_NAME = "CrimsonCollection.asi"
GUESS_DIRS = [  # only used to pre-fill the first-run question
    r"C:\Program Files (x86)\Steam\steamapps\common\Crimson Desert\bin64",
    r"D:\SteamLibrary\steamapps\common\Crimson Desert\bin64",
    r"E:\SteamLibrary\steamapps\common\Crimson Desert\bin64",
    "~/.local/share/Steam/steamapps/common/Crimson Desert/bin64",
    "~/.steam/steam/steamapps/common/Crimson Desert/bin64",
    "~/.var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps/common/Crimson Desert/bin64",
]

# ----------------------------------------------------------------- mod RVAs (v1.3.10)
FN_MODULE_INFO = 0x1281B0   # returns &struct whose first qword is the game exe base
FN_PLAYER      = 0x12AF40   # returns local player actor or 0
FN_SAFE_READ64 = 0x128830   # bool safeRead64(void* addr, uint64* out) (SEH guarded)
FN_CHECKCOOKIE = 0x19CCE0   # __security_check_cookie
SITE_CREATE    = 0x5CA01
SITE_REMOVE    = 0x5CAA3
FN_FIND_COMP   = 0x43780    # longlong fn(char* className, longlong* cacheOut)
FN_FIND_END    = 0x43984    # first byte after that function

EXPECT = {  # rva: original bytes -- proves this is v1.3.10
    SITE_CREATE:    "E8 3A 8F FE FF 48 8B D8 48 85 C0 0F 84 C4 05 00 00",
    SITE_REMOVE:    "E8 98 8E FE FF 48 8B D8 48 85 C0 0F 84 F0 04 00 00",
    FN_FIND_COMP:   "41 54 41 56 41 57 48 81 EC F0 00 00 00 48 8B 05 2C F6 29 00 "
                    "48 33 C4 48 89 84 24 D8 00 00 00",          # 0x1F-byte prologue
    FN_MODULE_INFO: "48 83 EC 28 48 83 3D 74 38 22 00 00",
    FN_PLAYER:      "40 53 48 83 EC 20 48 8B 0D 03 24 22 00",
    FN_SAFE_READ64: "48 8D 81 00 00 FF FF 49 B8 FF FF FE FF FF 7F 00 00",
    FN_CHECKCOOKIE: None,  # only checked for being inside .text
}
EXPECT_STR = {0x1EDB78: b".?AVTrocTrCreateOrChangePinMarkerAck@pa@@",
              0x1EDCA8: b".?AVTrocTrRemovePinMarkerAck@pa@@",
              0x1EDAE0: b".?AVClientSelfContentsMiscActorComponent@pa@@"}

# ----------------------------------------------------------------- game patterns
PAT_CREATE = ("48 8B 81 ?? ?? ?? ?? 80 78 01 01 75 ?? 80 B9 ?? ?? ?? ?? 00 74 ?? 48 8B 49 68 "
              "4C 8D 4D ?? 44 0F B6 85 ?? ?? ?? ?? 48 8D 55 ?? 48 8B 89 68 01 00 00 E8")
PAT_REMOVE = ("48 8B 81 ?? ?? ?? ?? 80 78 01 01 75 ?? 80 B9 ?? ?? ?? ?? 00 74 ?? 48 8B 49 68 "
              "44 0F B6 4D ?? 4C 8D 45 ?? 48 8D 55 ?? 48 8B 89 68 01 00 00 E8")
PRO_CREATE = bytes.fromhex("44 88 44 24 18 48 89 54 24 10")
PRO_REMOVE = bytes.fromhex("48 89 5C 24 08 48 89 74 24 10")


def die(msg):
    print("\nABORTED: " + msg + "\nNothing was written.")
    sys.exit(1)


class PE:
    def __init__(self, path):
        with open(path, "rb") as f:
            self.data = f.read()
        d = self.data
        if d[:2] != b"MZ":
            die(f"{path} is not a PE file")
        e = struct.unpack_from("<I", d, 0x3C)[0]
        if d[e:e + 4] != b"PE\0\0":
            die(f"{path} is not a PE file")
        nsec, = struct.unpack_from("<H", d, e + 6)
        optsz, = struct.unpack_from("<H", d, e + 20)
        self.opt = e + 24
        if struct.unpack_from("<H", d, self.opt)[0] != 0x20B:
            die(f"{path} is not 64-bit")
        self.base, = struct.unpack_from("<Q", d, self.opt + 24)
        self.secs = []
        for i in range(nsec):
            o = self.opt + optsz + 40 * i
            vsz, va, rsz, raw = struct.unpack_from("<IIII", d, o + 8)
            ch, = struct.unpack_from("<I", d, o + 36)
            self.secs.append((d[o:o + 8].rstrip(b"\0").decode(errors="replace"),
                              va, vsz, raw, rsz, ch))

    def datadir(self, i):
        return struct.unpack_from("<II", self.data, self.opt + 112 + 8 * i)

    def off(self, rva):
        for _, va, vsz, raw, rsz, _ in self.secs:
            if va <= rva < va + min(vsz or rsz, rsz):
                return raw + rva - va
        raise ValueError(f"RVA {rva:#x} not backed by file data")

    def rva(self, off):
        for _, va, _, raw, rsz, _ in self.secs:
            if raw <= off < raw + rsz:
                return va + off - raw
        raise ValueError(f"offset {off:#x} not in a section")

    def is_exec(self, rva):
        return any(va <= rva < va + vsz and ch & 0x20000000
                   for _, va, vsz, _, _, ch in self.secs)

    def exec_secs(self):
        return [s for s in self.secs if s[5] & 0x20000000]

    def runtime_functions(self):
        rva, sz = self.datadir(3)
        o = self.off(rva)
        return [struct.unpack_from("<III", self.data, o + 12 * k) for k in range(sz // 12)]


def rx(p):
    return re.compile(b"".join(b"." if t == "??" else re.escape(bytes([int(t, 16)]))
                               for t in p.split()), re.S)


def rel32_target(buf, at, src_rva):
    """Decode the rel32 of the instruction whose opcode ends at buf[at-1]."""
    return src_rva + at + 4 + struct.unpack_from("<i", buf, at)[0]


# ----------------------------------------------------------------- game exe analysis
def primary_function(exe, funcs, starts, rva):
    i = bisect.bisect_right(starts, rva) - 1
    if i < 0 or not (funcs[i][0] <= rva < funcs[i][1]):
        return None
    b, _, u = funcs[i]
    d = exe.data
    uo = exe.off(u)
    for _ in range(32):  # follow chained unwind info to the real function start
        if not (d[uo] >> 3) & 4:
            break
        cnt = d[uo + 2]
        b, _, u = struct.unpack_from("<III", d, uo + 4 + 2 * ((cnt + 1) & ~1))
        uo = exe.off(u)
    return b


def scan_sites(exe, pat, prologue, name):
    r = rx(pat)
    n = len(pat.split())
    hits = []
    for _, va, vsz, raw, rsz, _ in exe.exec_secs():
        for m in r.finditer(exe.data, raw, raw + min(vsz, rsz)):
            site = exe.rva(m.start())
            call_at = m.start() + n - 1
            tgt = site + n - 1 + 5 + struct.unpack_from("<i", exe.data, call_at + 1)[0]
            try:
                pro = exe.data[exe.off(tgt):exe.off(tgt) + len(prologue)]
            except ValueError:
                continue
            if exe.is_exec(tgt) and pro == prologue:
                hits.append((site, tgt))
    print(f"  {name}: {len(hits)} site(s) with matching callee: "
          + ", ".join(f"{s:#x}->{t:#x}" for s, t in hits))
    return hits


def vtable_slots(exe, fn_rva):
    needle = struct.pack("<Q", exe.base + fn_rva)
    out, i = [], 0
    while (i := exe.data.find(needle, i)) != -1:
        try:
            out.append(exe.rva(i))
        except ValueError:
            pass
        i += 8
    return out


def analyse_exe(path):
    print(f"Reading game: {path}")
    exe = PE(path)
    creates = scan_sites(exe, PAT_CREATE, PRO_CREATE, "create")
    removes = scan_sites(exe, PAT_REMOVE, PRO_REMOVE, "remove")
    if len(removes) != 1:
        die(f"expected exactly 1 remove site, found {len(removes)} (different game build?)")
    if not creates:
        die("no create site found (different game build?)")

    rsite = removes[0][0]
    d = exe.data

    def offs(s):
        o = exe.off(s)
        return d[o + 3:o + 7], d[o + 15:o + 19]

    funcs = exe.runtime_functions()
    starts = [f[0] for f in funcs]
    rfn = primary_function(exe, funcs, starts, rsite)
    rslots = vtable_slots(exe, rfn) if rfn else []
    print(f"  remove site {rsite:#x} is in handler {rfn:#x}, table slot(s) "
          + ", ".join(hex(x) for x in rslots))

    chosen = []
    for site, _ in creates:
        if offs(site) != offs(rsite):
            continue
        cfn = primary_function(exe, funcs, starts, site)
        if cfn is None or site - cfn >= 0x900:
            continue
        # The create handler's table slot sits right before the remove handler's
        # (each message handler table is 3 pointers = 0x18 bytes).
        if any(s + 0x18 in rslots for s in vtable_slots(exe, cfn)):
            chosen.append(site)
    if len(chosen) != 1:
        die(f"could not pick the create site unambiguously (candidates: {chosen})")
    csite = chosen[0]
    if max(csite, rsite) > 0x7FFFFFFF:
        die("site RVA out of imm32 range")
    print(f"  -> create site {csite:#x}, remove site {rsite:#x} "
          f"(struct offsets +3={offs(csite)[0].hex()} +0xF={offs(csite)[1].hex()})")
    return csite, rsite


# ----------------------------------------------------------------- tiny assembler
def assemble(at_rva, items):
    """items: bytes | ('call', rva) | ('jcc', cc_byte, label) | ('jmp', label) | ('L', name)"""
    def size(it):
        if isinstance(it, bytes): return len(it)
        return {"call": 5, "jcc": 6, "jmp": 5, "L": 0}[it[0]]
    labels, pc = {}, at_rva
    for it in items:
        if isinstance(it, tuple) and it[0] == "L":
            labels[it[1]] = pc
        pc += size(it)
    out, pc, checks = bytearray(), at_rva, []
    for it in items:
        if isinstance(it, bytes):
            out += it
        elif it[0] == "call":
            out += b"\xE8" + struct.pack("<i", it[1] - (pc + 5)); checks.append((len(out) - 4, it[1]))
        elif it[0] == "jmp":
            out += b"\xE9" + struct.pack("<i", labels[it[1]] - (pc + 5)); checks.append((len(out) - 4, labels[it[1]]))
        elif it[0] == "jcc":
            out += bytes([0x0F, it[1]]) + struct.pack("<i", labels[it[2]] - (pc + 6)); checks.append((len(out) - 4, labels[it[2]]))
        pc += size(it)
    for at, want in checks:  # independent re-decode of every displacement
        got = rel32_target(out, at, at_rva)
        if got != want:
            die(f"internal displacement error at {at_rva + at:#x}: {got:#x} != {want:#x}")
    return bytes(out)


H = bytes.fromhex
JZ, JNZ = 0x84, 0x85


def build_site_patch(site_rva, game_rva):
    code = assemble(site_rva, [
        ("call", FN_MODULE_INFO),       # rax = &moduleInfo
        H("48 8B 00"),                  # mov rax,[rax]        ; exe base
        H("48 05") + struct.pack("<I", game_rva),  # add rax, site_rva
        H("48 8B D8"),                  # mov rbx,rax
    ])
    assert len(code) == 17
    return code


def build_find_component(prologue):
    items = [
        prologue,                       # original push r12/r14/r15, sub rsp,0F0h, GS cookie
        # keep the original's unwind data truthful: it says these sit in home slots
        H("48 89 AC 24 28 01 00 00"),   # mov [rsp+128h],rbp
        H("48 89 B4 24 E8 00 00 00"),   # mov [rsp+0E8h],rsi
        H("48 89 BC 24 E0 00 00 00"),   # mov [rsp+0E0h],rdi
        H("48 89 9C 24 20 01 00 00"),   # mov [rsp+120h],rbx
        H("4C 8B F9"),                  # mov r15,rcx   className
        H("4C 8B F2"),                  # mov r14,rdx   cacheOut
        H("48 85 C9"), ("jcc", JZ, "fail"),
        H("81 79 04") + b"Clie", ("jcc", JNZ, "fail"),   # ".?AVClie..."
        H("81 79 0E") + b"Cont", ("jcc", JNZ, "fail"),   # "...SelfCont..."
        ("call", FN_PLAYER),
        H("48 85 C0"), ("jcc", JZ, "fail"),
        H("4C 8B E0"),                  # mov r12,rax   actor
        H("48 8D 48 68"),               # lea rcx,[rax+68h]
        H("48 8D 54 24 30"),            # lea rdx,[rsp+30h]
        ("call", FN_SAFE_READ64), H("84 C0"), ("jcc", JZ, "fail"),
        H("48 8B 4C 24 30"),            # mov rcx,[rsp+30h]
        H("48 81 C1 68 01 00 00"),      # add rcx,168h
        H("48 8D 54 24 38"),            # lea rdx,[rsp+38h]
        ("call", FN_SAFE_READ64), H("84 C0"), ("jcc", JZ, "fail"),
        H("48 8B 4C 24 38"),            # mov rcx,[rsp+38h]  component
        H("48 83 C1 08"),               # add rcx,8
        H("48 8D 54 24 40"),            # lea rdx,[rsp+40h]
        ("call", FN_SAFE_READ64), H("84 C0"), ("jcc", JZ, "fail"),
        H("48 8B 44 24 40"),            # mov rax,[rsp+40h]  owner
        H("49 3B C4"), ("jcc", JNZ, "fail"),   # owner == actor ?
        H("48 8B 44 24 38"),            # mov rax,component
        ("jmp", "store"),
        ("L", "fail"),
        H("33 C0"),                     # xor eax,eax
        ("L", "store"),
        H("4D 85 F6"), ("jcc", JZ, "done"),    # if (cacheOut) *cacheOut = rax
        H("49 89 06"),
        ("L", "done"),
        H("48 8B 8C 24 D8 00 00 00"),   # mov rcx,[rsp+0D8h]
        H("48 33 CC"),                  # xor rcx,rsp
        ("call", FN_CHECKCOOKIE),       # preserves rax
        H("48 81 C4 F0 00 00 00"),      # add rsp,0F0h
        H("41 5F 41 5E 41 5C C3"),      # pop r15/r14/r12; ret
    ]
    code = assemble(FN_FIND_COMP, items)
    room = FN_FIND_END - FN_FIND_COMP
    if len(code) > room:
        die("replacement function does not fit")
    return code + b"\xCC" * (room - len(code))


# ----------------------------------------------------------------- config
def clean_path(p):
    return os.path.normpath(os.path.expanduser(p.strip().strip('"').strip("'")))


def ask_file(question, default, name):
    while True:
        hint = f"\n  (press Enter for: {default})" if default else ""
        try:
            ans = input(f"{question}{hint}\n> ").strip()
        except EOFError:
            die("no saved config yet; run this once in a terminal to answer the questions")
        p = clean_path(ans) if ans else default
        if p and os.path.isdir(p):  # accept the folder too
            p = os.path.join(p, name)
        if p and os.path.isfile(p):
            return p
        print(f"  Not found: {p}. Paste the full path to the file (or its folder).")


def load_config(reconfigure):
    cfg = {}
    if os.path.isfile(CONFIG_PATH) and not reconfigure:
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                cfg = json.load(f)
        except (OSError, ValueError):
            print(f"  {CONFIG_PATH} is unreadable, asking again.")
            cfg = {}
    if all(os.path.isfile(cfg.get(k, "")) for k in ("exe", "asi")):
        return cfg["exe"], cfg["asi"]
    if cfg:
        print("  Saved paths no longer point to existing files, asking again.")

    print("First run: tell me where the files are (saved for next time).")
    guess = next((clean_path(g) for g in GUESS_DIRS
                  if os.path.isfile(os.path.join(clean_path(g), EXE_NAME))), "")
    exe = ask_file(f"Path to {EXE_NAME} (or the bin64 folder)",
                   os.path.join(guess, EXE_NAME) if guess else "", EXE_NAME)
    game_dir = os.path.dirname(exe)
    asi_default = os.path.join(game_dir, ASI_NAME)
    asi = ask_file(f"Path to {ASI_NAME} (or its folder)",
                   asi_default if os.path.isfile(asi_default) else "", ASI_NAME)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump({"exe": exe, "asi": asi}, f, indent=2)
    print(f"  Saved to {CONFIG_PATH}\n")
    return exe, asi


# ----------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="CrimsonCollection v1.3.10 patch for Crimson Desert 2.07.x")
    ap.add_argument("--dry-run", action="store_true", help="check everything, write nothing")
    ap.add_argument("--restore", action="store_true", help="put the .bak back")
    ap.add_argument("--reconfigure", action="store_true", help="ask for the paths again")
    a = ap.parse_args()
    a.exe, a.asi = load_config(a.reconfigure)
    bak = a.asi + ".bak"

    if a.restore:
        if not os.path.exists(bak):
            die(f"no backup at {bak}")
        shutil.copy2(bak, a.asi)
        print(f"Restored {a.asi} from {bak}")
        return

    for p in (a.exe, a.asi):
        if not os.path.isfile(p):
            die(f"file not found: {p}")

    print(f"Reading mod:  {a.asi}")
    asi = PE(a.asi)
    d = asi.data
    for rva, s in EXPECT_STR.items():
        if d[asi.off(rva):asi.off(rva) + len(s)] != s:
            die(f"string at {rva:#x} differs - this is not CrimsonCollection v1.3.10")
    for rva in (FN_MODULE_INFO, FN_PLAYER, FN_SAFE_READ64, FN_CHECKCOOKIE, FN_FIND_COMP):
        if not asi.is_exec(rva):
            die(f"{rva:#x} not in executable code")
    for rva in (FN_MODULE_INFO, FN_PLAYER, FN_SAFE_READ64):
        h = H(EXPECT[rva])
        if d[asi.off(rva):asi.off(rva) + len(h)] != h:
            die(f"helper at {rva:#x} differs - this is not CrimsonCollection v1.3.10")

    csite, rsite = analyse_exe(a.exe)

    prologue = H(EXPECT[FN_FIND_COMP])
    patches = [
        (SITE_CREATE, H(EXPECT[SITE_CREATE]), build_site_patch(SITE_CREATE, csite)),
        (SITE_REMOVE, H(EXPECT[SITE_REMOVE]), build_site_patch(SITE_REMOVE, rsite)),
        (FN_FIND_COMP, None, build_find_component(prologue)),
    ]

    buf = bytearray(d)
    state = []
    for rva, orig, new in patches:
        o = asi.off(rva)
        cur = bytes(buf[o:o + len(new)])
        if cur == new:
            state.append("done")
        elif (orig and cur == orig) or (orig is None and cur.startswith(prologue)
                                         and cur[len(prologue):len(prologue) + 3] == H("4C 8B F9")):
            state.append("orig")
        else:
            state.append("other")
    if all(s == "done" for s in state):
        print("\nAlready patched for this game build. Nothing to do.")
        return
    if "other" in state:
        # Possibly patched for an older game build: only accept if the .bak is pristine.
        if not os.path.exists(bak):
            die("mod bytes are neither v1.3.10 originals nor this patch, and no .bak exists")
        print("  Mod was patched before (other game build?) - re-patching from the .bak.")
        buf = bytearray(open(bak, "rb").read())
        if len(buf) != len(d):
            die(".bak has a different size")
        for rva, orig, new in patches:
            o = asi.off(rva)
            if orig and buf[o:o + len(orig)] != orig:
                die(".bak is not an original v1.3.10")
            if orig is None and buf[o:o + len(prologue)] != prologue:
                die(".bak is not an original v1.3.10")

    for rva, orig, new in patches:
        o = asi.off(rva)
        buf[o:o + len(new)] = new
        print(f"  patch {rva:#07x} (file {o:#x}): {len(new)} bytes")

    # final re-verification straight from the output buffer
    for site, game in ((SITE_CREATE, csite), (SITE_REMOVE, rsite)):
        o = asi.off(site)
        assert buf[o] == 0xE8 and rel32_target(buf, o + 1, site - o) == FN_MODULE_INFO
        assert struct.unpack_from("<I", buf, o + 10)[0] == game
    if len(buf) != len(d):
        die("size changed")

    if a.dry_run:
        print("\nDry run OK - every check passed. Run again without --dry-run to apply.")
        return
    if not os.path.exists(bak):
        shutil.copy2(a.asi, bak)
        print(f"  backup: {bak}")
    else:
        print(f"  backup already exists, kept: {bak}")
    tmp = a.asi + ".tmp"
    with open(tmp, "wb") as f:
        f.write(buf)
    os.replace(tmp, a.asi)
    print(f"\nPatched {a.asi}")


if __name__ == "__main__":
    main()
