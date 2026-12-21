"""Compares shelf.rahash with rcheevos on made-up discs and ROMs.

    python3 tests/test_hashes.py RAHASH_TOOL WORKDIR

RAHASH_TOOL: a build of rcheevos' rc_hash_generate_from_file taking
"console path" (tests/rahash.c)."""
import os
import random
import struct
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from shelf import rahash  # noqa: E402
import isomake  # noqa: E402

tool, work = sys.argv[1], sys.argv[2]
os.makedirs(work, exist_ok=True)
r = random.Random(5)
rnd = lambda n: bytes(r.getrandbits(8) for _ in range(n))
fails = 0


def check(console_id, fn, path):
    global fails
    want = subprocess.run([tool, str(console_id), path], capture_output=True, text=True).stdout.strip()
    got = fn(path) or "-"
    ok = want == got
    fails += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {os.path.basename(path):34s} rcheevos {want}  shelf {got}")


# PS2: SYSTEM.CNF + the ELF; also one in a folder, one with CRLF and odd spacing
elf = b"\x7fELF" + rnd(300000)
p = os.path.join(work, "ps2.iso")
open(p, "wb").write(isomake.make({"SYSTEM.CNF": b"BOOT2 = cdrom0:\\SLUS_123.45;1\r\nVER = 1.00\r\nVMODE = NTSC\r\n",
                                  "SLUS_123.45": elf, "DATA.BIN": rnd(5000)}))
check(21, rahash.ps2, p)
p = os.path.join(work, "ps2-sub.iso")
open(p, "wb").write(isomake.make({"SYSTEM.CNF": b"BOOT2=cdrom0:\\GAME\\MAIN.ELF;1\n", "GAME\\MAIN.ELF": elf[:70001]}))
check(21, rahash.ps2, p)
p = os.path.join(work, "ps2-big.iso")
open(p, "wb").write(isomake.make({"SYSTEM.CNF": b"VER=1\nBOOT2    =   cdrom0:\\\\SCES_500.00;1\n", "SCES_500.00": rnd(2048 * 3)}))
check(21, rahash.ps2, p)

# PS2 as ZSO (needs lz4)
try:
    from shelf.ps2lib import zso_tool
    p = os.path.join(work, "ps2z.iso")
    open(p, "wb").write(isomake.make({"SYSTEM.CNF": b"BOOT2 = cdrom0:\\SLUS_999.99;1\n", "SLUS_999.99": elf}))
    want = rahash.ps2(p)
    zso_tool.compress_iso(p, min_saving=-1)
    z = p[:-4] + ".zso"
    got = rahash.ps2(z)
    print(f"{'ok  ' if want == got else 'FAIL'} {'ps2z.zso (same as its ISO)':34s} iso {want}  zso {got}")
    fails += want != got
except ImportError as e:
    print("skip ZSO:", e)

# PS1: raw MODE2/2352 .bin and a cooked ISO
exe = b"PS-X EXE" + bytes(20) + struct.pack("<I", 4096) + rnd(6000)
iso = isomake.make({"SYSTEM.CNF": b"BOOT = cdrom:\\SLUS_007.01;1\r\nTCB = 4\r\n", "SLUS_007.01": exe})
p = os.path.join(work, "psx.iso")
open(p, "wb").write(iso)
check(12, rahash.psx, p)
p = os.path.join(work, "psx.bin")
open(p, "wb").write(isomake.to_raw(iso, 0, 2))
check(12, rahash.psx, p)
p = os.path.join(work, "psx-noncnf.iso")
open(p, "wb").write(isomake.make({"PSX.EXE": b"NOTAPSX" + rnd(4000)}))
check(12, rahash.psx, p)

# N64 in its three byte orders (and over 64 MB: capped)
rom = b"\x80\x37\x12\x40" + rnd(2 * 1024 * 1024 - 4)
for name, data in (("rom.z64", rom), ("rom.v64", rahash.n64_to_z64(rom, "v64")),
                   ("rom.n64", rahash.n64_to_z64(rom, "n64"))):
    p = os.path.join(work, name)
    open(p, "wb").write(data)
    check(2, rahash.n64, p)
p = os.path.join(work, "big.z64")
with open(p, "wb") as f:
    f.write(rom)
    f.truncate(65 * 1024 * 1024)
check(2, rahash.n64, p)

# Dreamcast GD-ROM: track01 data, track02 audio, track03 at LBA 45000 with IP.BIN
ip = bytearray(b"SEGA SEGAKATANA SEGA ENTERPRISES".ljust(0x8000, b"\0"))
ip[0x40:0x50] = b"T-12345N        "
ip[0x60:0x70] = b"1ST_READ.BIN    "
ip[0x80:0x90] = b"TEST GAME       "
t3 = isomake.make({"1ST_READ.BIN": rnd(100000), "OTHER.BIN": rnd(3000)}, offset=45000)
t3 = bytes(ip[:16 * 2048]) + t3[16 * 2048:]
d = os.path.join(work, "dc")
os.makedirs(d, exist_ok=True)
open(os.path.join(d, "track01.bin"), "wb").write(isomake.to_raw(isomake.make({"README.TXT": b"x"}), 0, 1))
open(os.path.join(d, "track02.raw"), "wb").write(bytes(2352 * 300))
open(os.path.join(d, "track03.bin"), "wb").write(isomake.to_raw(t3, 45000, 1))
open(os.path.join(d, "disc.gdi"), "w").write("3\n1 0 4 2352 track01.bin 0\n2 450 0 2352 track02.raw 0\n"
                                               "3 45000 4 2352 track03.bin 0\n")
check(40, rahash.dreamcast, os.path.join(d, "disc.gdi"))
# boot file only in the last track (as on most GD-ROMs)
d2 = os.path.join(work, "dc2")
os.makedirs(d2, exist_ok=True)
exe_lba = 300000
t3b = isomake.make({"1ST_READ.BIN": b"", "X.BIN": rnd(4000)}, offset=45000)
# point 1ST_READ.BIN at a sector past track 03, in track 05
t3b = bytearray(bytes(ip[:16 * 2048]) + t3b[16 * 2048:])
root = 20 * 2048
pos = root
while t3b[pos]:
    if t3b[pos + 33:pos + 45] == b"1ST_READ.BIN":
        t3b[pos + 2:pos + 10] = isomake.both32(exe_lba)
        t3b[pos + 10:pos + 18] = isomake.both32(50000)
    pos += t3b[pos]
open(os.path.join(d2, "track01.bin"), "wb").write(isomake.to_raw(isomake.make({"A": b"x"}), 0, 1))
open(os.path.join(d2, "track02.raw"), "wb").write(bytes(2352 * 300))
open(os.path.join(d2, "track03.bin"), "wb").write(isomake.to_raw(bytes(t3b), 45000, 1))
open(os.path.join(d2, "track04.raw"), "wb").write(bytes(2352 * 100))
tail = bytes(2048 * 10) + rnd(60000)
open(os.path.join(d2, "track05.bin"), "wb").write(isomake.to_raw(tail.ljust(2048 * 40, b"\0"), exe_lba - 10, 1))
open(os.path.join(d2, "disc.gdi"), "w").write(
    "5\n1 0 4 2352 track01.bin 0\n2 450 0 2352 track02.raw 0\n3 45000 4 2352 track03.bin 0\n"
    f"4 {45000 + len(t3b) // 2048} 0 2352 track04.raw 0\n5 {exe_lba - 10} 4 2352 track05.bin 0\n")
check(40, rahash.dreamcast, os.path.join(d2, "disc.gdi"))

# GameCube: header, apploader sizes, a DOL table
gc = bytearray(rnd(0x60000))
gc[0x1C:0x20] = b"\xC2\x33\x9F\x3D"
gc[0x2454:0x245C] = struct.pack(">II", 0x1000, 0x200)
gc[0x420:0x424] = struct.pack(">I", 0x40000)
dol = bytearray(0xD8)
dol[0:4] = struct.pack(">I", 0x100)
dol[0x90:0x94] = struct.pack(">I", 0x8000)
dol[4 * 7:4 * 8] = struct.pack(">I", 0x9000)
dol[0x90 + 4 * 7:0x94 + 4 * 7] = struct.pack(">I", 0x2000)
gc[0x40000:0x400D8] = dol
p = os.path.join(work, "gc.iso")
open(p, "wb").write(gc)
check(16, rahash.gamecube, p)

# Wii (encrypted) from the setup page's test generator, and as WBFS
wiidisc = os.environ.get("WII_TEST_DISC")
if wiidisc:
    check(19, rahash.wii, wiidisc)
    wb = os.environ.get("WII_TEST_WBFS")
    if wb:  # rcheevos has no WBFS reader: compare with the disc's hash
        want, got = rahash.wii(wiidisc), rahash.wii(wb)
        print(f"{'ok  ' if want == got else 'FAIL'} {'WBFS (same as its disc)':34s} iso {want}  wbfs {got}")
        fails += want != got

print("all match" if not fails else f"{fails} differ")
sys.exit(1 if fails else 0)
