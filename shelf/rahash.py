"""
RetroAchievements hashes, the way rcheevos computes them (src/rhash), for
the consoles Retro Shelf handles. Each function follows its rcheevos
counterpart step by step, quirks included, because a hash that differs by
one byte is a different hash; tests/test_hashes.py checks them against
rcheevos itself.

  wii(path)        rc_hash_wii (disc)          console 19
  gamecube(path)   rc_hash_gamecube            console 16
  ps2(path)        rc_hash_ps2                 console 21
  psx(path)        rc_hash_psx                 console 12
  n64(path)        rc_hash_n64                 console 2
  dreamcast(path)  rc_hash_dreamcast (.gdi)    console 40

Disc images may be ISO, or for the PlayStations ZSO/CSO too (read through
their decompressors: the hash is of the disc, not the file). A Wii image
may be WBFS (blocks it left out read as zeros).
"""

import hashlib
import os
import re
import struct

MAX_BUFFER = 64 * 1024 * 1024
SYNC = bytes([0x00] + [0xFF] * 10 + [0x00])


# ---------------------------------------------------------------- files

class Raw:
    """A plain file, or the parts of a split one, as one byte range."""

    def __init__(self, paths):
        self.files = [open(p, "rb") for p in paths]
        self.starts = [0]
        for f in self.files:
            f.seek(0, 2)
            self.starts.append(self.starts[-1] + f.tell())
        self.size = self.starts[-1]

    def pread(self, off, n):
        out = bytearray()
        while n > 0 and off < self.size:
            i = 0
            while off >= self.starts[i + 1]:
                i += 1
            take = min(n, self.starts[i + 1] - off)
            self.files[i].seek(off - self.starts[i])
            got = self.files[i].read(take)
            out += got
            if len(got) < take:
                break
            off += take
            n -= take
        return bytes(out)

    def close(self):
        for f in self.files:
            f.close()


class Stream:
    """A file-like object (a ZSO/CSO decompressor) as pread()."""

    def __init__(self, f):
        self.f = f
        f.seek(0, 2)
        self.size = f.tell()

    def pread(self, off, n):
        if off >= self.size or n <= 0:
            return b""
        self.f.seek(off)
        return self.f.read(n)

    def close(self):
        self.f.close()


def wbfs_parts(path):
    """GAMEID.wbfs, GAMEID.wbf1, GAMEID.wbf2... that exist."""
    parts = [path]
    base = path[:-4]
    for i in range(1, 10):
        p = f"{base}wbf{i}"
        if not os.path.exists(p):
            break
        parts.append(p)
    return parts


class Wbfs:
    """A WBFS file read as the disc it holds; left-out blocks are zeros."""

    def __init__(self, path):
        self.raw = Raw(wbfs_parts(path))
        h = self.raw.pread(0, 12)
        if h[:4] != b"WBFS" or not 9 <= h[8] <= 16 or not 15 <= h[9] <= 30:
            self.raw.close()
            raise ValueError("not a WBFS file")
        self.hd_shift, self.shift = h[8], h[9]
        self.n = (143432 * 2 * 0x8000) >> self.shift
        t = self.raw.pread((1 << self.hd_shift) + 0x100, self.n * 2)
        self.table = list(struct.unpack(f">{self.n}H", t))
        self.size = self.n << self.shift

    def present(self, off, n):
        b, last = off >> self.shift, (off + n - 1) >> self.shift
        return any(self.table[i] for i in range(b, min(last + 1, self.n)))

    def pread(self, off, n):
        out = bytearray()
        bs = 1 << self.shift
        while n > 0:
            blk, inside = off >> self.shift, off & (bs - 1)
            if blk >= self.n:
                break
            take = min(n, bs - inside)
            if self.table[blk] == 0:
                out += bytes(take)
            else:
                got = self.raw.pread((self.table[blk] << self.shift) + inside, take)
                out += got
                if len(got) < take:
                    break
            off += take
            n -= take
        return bytes(out)

    def close(self):
        self.raw.close()


def open_image(path):
    """A pread()-able view of a disc image: ISO, WBFS, ZSO, CSO."""
    low = path.lower()
    if low.endswith(".wbfs"):
        return Wbfs(path)
    if low.endswith(".zso") or low.endswith(".cso"):
        from .ps2lib.compressed_iso import ZsoFileWrapper, CsoFileWrapper
        return Stream((ZsoFileWrapper if low.endswith(".zso") else CsoFileWrapper)(path, 8))
    return Raw([path])


# ---------------------------------------------------------------- CD tracks (rcheevos cdreader.c)

def _msf_sector(h):
    m = (h[12] >> 4) * 10 + (h[12] & 15)
    s = (h[13] >> 4) * 10 + (h[13] & 15)
    f = (h[14] >> 4) * 10 + (h[14] & 15)
    return (m * 60 + s) * 75 + f - 150


class Track:
    """A CD track as rcheevos' cdreader sees it: where each sector's data is."""
    def __init__(self, img, sector_size=0, header=0, first=0, raw_data=2048):
        self.img, self.sector_size, self.header, self.first, self.raw_data = img, sector_size, header, first, raw_data

    def determine(self):
        """cdreader_determine_sector_size."""
        self.sector_size, self.header, self.raw_data = 0, 0, 2048
        toc = 16
        h = self.img.pread(toc * 2352, 32)
        if len(h) < 32:
            return
        if h[:12] == SYNC:
            self.sector_size = 2352
            self.header = 24 if h[25:30] == b"CD001" else 16
            self.first = _msf_sector(h) - toc
            return
        h = self.img.pread(toc * 2336, 32)
        if h[:12] == SYNC:
            self.sector_size = 2336
            self.header = 24 if h[25:30] == b"CD001" else 16
            self.first = _msf_sector(h) - toc
            return
        h = self.img.pread(toc * 2048, 32)
        if h[1:6] == b"CD001":
            self.sector_size, self.header = 2048, 0

    def read(self, sector, n):
        """cdreader_read_sector: n bytes from an absolute sector."""
        if sector < self.first:
            return b""
        start = (sector - self.first) * self.sector_size + self.header
        out = bytearray()
        while n > self.raw_data:
            got = self.img.pread(start, self.raw_data)
            out += got
            if len(got) < self.raw_data:
                return bytes(out)
            start += self.sector_size
            n -= self.raw_data
        out += self.img.pread(start, n)
        return bytes(out)

    def close(self):
        self.img.close()


def open_bin_track(path):
    """cdreader_open_bin_track: an ISO (or raw .bin) as track 1."""
    t = Track(open_image(path))
    t.determine()
    if t.sector_size == 0:
        size = t.img.size
        if size % 2352 == 0:
            t.sector_size, t.header = 2352, 24
        elif size % 2048 == 0:
            t.sector_size, t.header = 2048, 0
        elif size % 2336 == 0:
            t.sector_size, t.header = 2336, 8
        else:
            t.close()
            return None
    return t


def parse_gdi(path):
    """[(track, lba, type, sector_size, file)] from a .gdi sheet."""
    out = []
    with open(path, "r", errors="replace") as f:
        lines = f.read().splitlines()
    for line in lines[1:]:
        m = re.match(r'\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+("([^"]*)"|(\S+))', line)
        if m:
            out.append((int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)),
                        m.group(6) if m.group(6) is not None else m.group(7)))
    return out


def open_gdi_track(path, track):
    """cdreader_open_gdi_track for a numbered track, 'first_data' or 'last'."""
    rows = parse_gdi(path)
    if not rows:
        return None
    pick = None
    if track == "last":
        with open(path, "r", errors="replace") as f:
            want = int(re.match(r"\s*(\d+)", f.readline() or "0").group(1) or 0)
        pick = next((r for r in rows if r[0] == want), None)
    elif track == "first_data":
        pick = next((r for r in rows if r[2] == 4), None)
    else:
        pick = next((r for r in rows if r[0] == track), None)
    if pick is None:
        return None
    file = os.path.join(os.path.dirname(path), pick[4])
    if not os.path.exists(file):
        return None
    t = Track(Raw([file]))
    t.determine()
    if t.sector_size == 0:
        mode = f"MODE1/{pick[3]}"
        if mode.startswith("MODE1/2048"):
            t.sector_size, t.header = 2048, 0
        elif mode.startswith("MODE1/2352"):
            t.sector_size, t.header = 2352, 16
        else:
            t.close()
            return None
    t.first = pick[1]
    return t


def find_file_sector(t, path):
    """rc_cd_find_file_sector: (sector, size) of a file, or (0, 0)."""
    if path.startswith("\\"):
        path = path[1:]
    num_sectors = 0
    slash = path.rfind("\\")
    if slash >= 0:
        sector, _ = find_file_sector(t, path[:slash])
        if not sector:
            return 0, 0
        path = path[slash + 1:]
    else:
        pvd = t.read(t.first + 16, 256)
        if len(pvd) < 256:
            return 0, 0
        sector = pvd[158] | pvd[159] << 8 | pvd[160] << 16
        lbs = pvd[128] | pvd[129] << 8
        if lbs == 0:
            num_sectors = 1
        else:
            num_sectors = struct.unpack("<I", pvd[166:170])[0] // lbs
    name = path.encode("ascii", "replace")
    n = len(name)
    buf = t.read(sector, 2048)
    if not buf:
        return 0, 0
    buf = buf.ljust(2048, b"\0")
    pos = 0
    while True:
        if pos >= 2048 or buf[pos] == 0:
            if num_sectors > 1:
                num_sectors -= 1
                sector += 1
                nb = t.read(sector, 2048)
                if nb:
                    buf, pos = nb.ljust(2048, b"\0"), 0
                    continue
            break
        rec = buf[pos:]
        rec = rec + bytes(max(0, 64 + n - len(rec)))
        if (rec[32] == n or rec[33 + n:34 + n] == b";") and rec[33:33 + n].lower() == name.lower():
            return rec[2] | rec[3] << 8 | rec[4] << 16, struct.unpack("<I", rec[10:14])[0]
        pos += buf[pos]
    return 0, 0


def _cd_file(md5, t, sector, size):
    """rc_hash_cd_file."""
    buf = t.read(sector, 2048)
    if len(buf) < 2048:
        return False
    size = min(size, MAX_BUFFER)
    num = len(buf)
    if size < num:
        num = size
    buf = buf[:num]
    while True:
        md5.update(buf)
        if size <= num:
            break
        size -= num
        sector += 1
        buf = t.read(sector, 2048 if size >= 2048 else size)
        num = len(buf)
        if num == 0:
            break
    return True


def _playstation_exe(t, key, prefix):
    sector, _ = find_file_sector(t, "SYSTEM.CNF")
    if not sector:
        return None, 0, 0
    cnf = t.read(sector, 2047).split(b"\0")[0].decode("latin-1")
    # Like rcheevos: the key is only looked for at the start of a line.
    for line in cnf.split("\n"):
        if not line.startswith(key):
            continue
        p = len(key)
        while p < len(line) and line[p].isspace():
            p += 1
        if p >= len(line) or line[p] != "=":
            continue
        p += 1
        while p < len(line) and line[p].isspace():
            p += 1
        if line.startswith(prefix, p):
            p += len(prefix)
        while p < len(line) and line[p] == "\\":
            p += 1
        s = p
        while p < len(line) and not line[p].isspace() and line[p] != ";":
            p += 1
        exe = line[s:p][:63]
        sec, size = find_file_sector(t, exe)
        return exe, sec, size
    return None, 0, 0


# ---------------------------------------------------------------- consoles

def ps2(path):
    t = open_bin_track(path)
    if t is None:
        return None
    try:
        exe, sector, size = _playstation_exe(t, "BOOT2", "cdrom0:")
        if not sector or len(t.read(sector, 4)) < 4:
            return None
        md5 = hashlib.md5(exe.encode("latin-1"))
        if not _cd_file(md5, t, sector, size):
            return None
        return md5.hexdigest()
    finally:
        t.close()


def psx(path):
    t = open_bin_track(path)
    if t is None:
        return None
    try:
        exe, sector, size = _playstation_exe(t, "BOOT", "cdrom:")
        if not sector:
            sector, size = find_file_sector(t, "PSX.EXE")
            exe = "PSX.EXE" if sector else None
        if not sector:
            return None
        head = t.read(sector, 32)
        if len(head) < 32:
            return None
        if head[:7] == b"PS-X EX":  # rcheevos compares 7 bytes
            size = struct.unpack("<I", head[28:32])[0] + 2048
        md5 = hashlib.md5(exe.encode("latin-1"))
        if not _cd_file(md5, t, sector, size):
            return None
        return md5.hexdigest()
    finally:
        t.close()


def n64(path):
    """A ROM's hash, in the N64's own byte order whatever the file's is."""
    with open(path, "rb") as f:
        first = f.read(1)
        if not first:
            return None
        kind = {0x80: "z64", 0x37: "v64", 0x40: "n64", 0xE8: "ndd", 0x22: "ndd"}.get(first[0])
        if kind is None:
            return None
        f.seek(0, 2)
        remaining = min(f.tell(), MAX_BUFFER)
        f.seek(0)
        md5 = hashlib.md5()
        while remaining > 0:
            chunk = f.read(min(65536, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            if kind in ("v64", "n64"):
                chunk = n64_to_z64(chunk, kind)
            md5.update(chunk)
        return md5.hexdigest()


def n64_to_z64(data, kind):
    """Byte order: v64 swaps each 16-bit pair, n64 reverses each 32-bit word."""
    n = len(data)
    if kind == "v64":
        b = bytearray(data[:n & ~1])
        b[0::2], b[1::2] = data[1:n & ~1:2], data[0:n & ~1:2]
        return bytes(b) + data[n & ~1:]
    if kind == "n64":
        m = n & ~3
        b = bytearray(m)
        b[0::4], b[1::4], b[2::4], b[3::4] = data[3:m:4], data[2:m:4], data[1:m:4], data[0:m:4]
        return bytes(b) + data[m:]
    return data


def n64_kind(first_byte):
    return {0x80: "z64", 0x37: "v64", 0x40: "n64", 0xE8: "ndd", 0x22: "ndd"}.get(first_byte)


def dreamcast(path):
    """GD-ROM in a .gdi sheet (and MIL-CD data tracks in one)."""
    if not path.lower().endswith(".gdi"):
        return None
    t = open_gdi_track(path, 3)
    buf = t.read(t.first, 256) if t else b""
    if buf[:16] != b"SEGA SEGAKATANA ":
        if t:
            t.close()
        t = open_gdi_track(path, "first_data")
        if t is None:
            return None
        buf = t.read(t.first, 256)
        if buf[:16] != b"SEGA SEGAKATANA ":
            t.close()
            return None
    try:
        md5 = hashlib.md5(buf[:256])
        i = 0
        while i < 16 and not chr(buf[96 + i]).isspace():
            i += 1
        if i == 0:
            return None
        exe = buf[96:96 + i].decode("latin-1")
        sector, size = find_file_sector(t, exe)
        if not sector:
            return None
        if not t.read(sector, 1):
            t.close()
            t = open_gdi_track(path, "last")
            if t is None:
                return None
        if not _cd_file(md5, t, sector, size):
            return None
        return md5.hexdigest()
    finally:
        if t:
            t.close()


def _nintendo_partition(md5, img, part, shift):
    """rc_hash_nintendo_disc_partition."""
    q = img.pread(part + 0x2440 + 0x14, 8)
    body, trailer = struct.unpack(">II", q)
    header = min(0x2440 + 0x20 + body + trailer, 1024 * 1024)
    buf = img.pread(part, header).ljust(header, b"\0")
    md5.update(buf)
    dol = struct.unpack(">I", buf[0x420:0x424])[0] << shift
    addr = img.pread(part + dol, 0xD8).ljust(0xD8, b"\0")
    for ix in range(18):
        off = struct.unpack(">I", addr[ix * 4:ix * 4 + 4])[0] << shift
        size = struct.unpack(">I", addr[0x90 + ix * 4:0x94 + ix * 4])[0] << shift
        if size == 0:
            continue
        pos = part + off
        while size > 0:
            take = min(size, 1024 * 1024)
            md5.update(img.pread(pos, take).ljust(take, b"\0"))
            pos += take
            size -= take


def gamecube(path):
    img = open_image(path)
    try:
        if img.pread(0x1C, 4) != b"\xC2\x33\x9F\x3D":
            return None
        md5 = hashlib.md5()
        _nintendo_partition(md5, img, 0, 0)
        return md5.hexdigest()
    finally:
        img.close()


def wii(path):
    """rc_hash_wii_disc. Its 32 MB stretch is read from each partition's
    data offset counted from the start of the disc (not the partition):
    on a real disc that is the update partition, which is why a WBFS that
    left it out hashes differently."""
    img = open_image(path) if not hasattr(path, "pread") else path
    try:
        if img.pread(0x18, 4) != b"\x5D\x1C\x9E\xA3":
            return None
        encrypted = img.pread(0x61, 1) == b"\0"
        md5 = hashlib.md5(img.pread(0, 0x80))
        md5.update(img.pread(0x4E000, 4))
        info = struct.unpack(">8I", img.pread(0x40000, 32))
        parts = []
        for j in range(0, 8, 2):
            at = info[j + 1] << 2
            for i in range(info[j]):
                parts.append(struct.unpack(">II", img.pread(at + i * 8, 8)))
        if not parts:
            return None
        for poff4, ptype in parts:
            if ptype == 1:
                continue
            p = poff4 << 2
            tmd_size, tmd_off = struct.unpack(">II", img.pread(p + 0x2A4, 8))
            tmd_size = min(tmd_size, 0x7C00)
            md5.update(img.pread(p + (tmd_off << 2), tmd_size).ljust(tmd_size, b"\0"))
            data_off, data_size = struct.unpack(">II", img.pread(p + 0x2B8, 8))
            data_off <<= 2
            data_size <<= 2
            if encrypted:
                for ix in range(min(data_size // 0x8000, 1024)):
                    md5.update(img.pread(data_off + ix * 0x8000 + 0x400, 0x7C00).ljust(0x7C00, b"\0"))
            else:
                _nintendo_partition(md5, img, data_off, 2)
        return md5.hexdigest()
    finally:
        if not hasattr(path, "pread"):
            img.close()


HASHERS = {"wii": wii, "gc": gamecube, "ps2": ps2, "psx": psx, "n64": n64, "dc": dreamcast}
