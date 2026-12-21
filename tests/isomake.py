"""A small ISO 9660 writer for test discs: files in the root and in
subfolders (one level), and an LBA offset for Dreamcast data tracks
(mkisofs -C 0,OFFSET)."""
import struct

S = 2048


def both16(v):
    return struct.pack("<H", v) + struct.pack(">H", v)


def both32(v):
    return struct.pack("<I", v) + struct.pack(">I", v)


def record(name, lba, size, is_dir):
    n = len(name)
    length = 33 + n + (1 - n % 2)
    r = bytes([length, 0]) + both32(lba) + both32(size) + bytes([100, 1, 1, 0, 0, 0, 0]) + \
        bytes([2 if is_dir else 0, 0, 0]) + both16(1) + bytes([n]) + name
    return r + bytes(length - len(r))


def make(files, offset=0, volume=b"TEST"):
    """files: {"NAME.EXT": bytes, "DIR\\NAME.EXT": bytes}. Returns the image
    (whose sector i is disc sector offset+i)."""
    root_files = {k: v for k, v in files.items() if "\\" not in k}
    dirs = {}
    for k, v in files.items():
        if "\\" in k:
            d, f = k.split("\\", 1)
            dirs.setdefault(d, {})[f] = v
    # layout: 16 system, 16 PVD, 17 term, 18 L path, 19 M path, 20 root, 21.. dirs, then files
    lba = 20
    root_lba = lba
    lba += 1
    dir_lba = {}
    for d in sorted(dirs):
        dir_lba[d] = lba
        lba += 1
    file_lba = {}
    for k in sorted(files):
        file_lba[k] = lba
        lba += max(1, (len(files[k]) + S - 1) // S)
    total = lba
    img = bytearray(total * S)

    def put(sector, data):
        img[sector * S:sector * S + len(data)] = data

    def dir_sector(self_lba, parent_lba, entries):
        b = record(b"\0", self_lba + offset, S, True) + record(b"\1", parent_lba + offset, S, True)
        for name, (l, size, isd) in sorted(entries.items()):
            b += record(name.encode() + (b"" if isd else b";1"), l + offset, size, isd)
        assert len(b) <= S
        return b

    ents = {d: (dir_lba[d], S, True) for d in dirs}
    ents.update({k: (file_lba[k], len(v), False) for k, v in root_files.items()})
    put(root_lba, dir_sector(root_lba, root_lba, ents))
    for d in dirs:
        put(dir_lba[d], dir_sector(dir_lba[d], root_lba,
                                    {f: (file_lba[d + "\\" + f], len(v), False) for f, v in dirs[d].items()}))
    for k, v in files.items():
        put(file_lba[k], v)
    pt = struct.pack("<BBIH", 1, 0, root_lba + offset, 1) + b"\0\0"
    for d in sorted(dirs):
        nm = d.encode()
        pt += struct.pack("<BBIH", len(nm), 0, dir_lba[d] + offset, 1) + nm + (b"\0" if len(nm) % 2 else b"")
    ptm = struct.pack(">BBIH", 1, 0, root_lba + offset, 1) + b"\0\0"
    for d in sorted(dirs):
        nm = d.encode()
        ptm += struct.pack(">BBIH", len(nm), 0, dir_lba[d] + offset, 1) + nm + (b"\0" if len(nm) % 2 else b"")
    put(18, pt)
    put(19, ptm)
    pvd = bytearray(S)
    pvd[0:6] = b"\x01CD001"
    pvd[6] = 1
    pvd[40:72] = volume.ljust(32)
    pvd[80:88] = both32(total + offset)
    pvd[120:124] = both16(1)
    pvd[124:128] = both16(1)
    pvd[128:132] = both16(S)
    pvd[132:140] = both32(len(pt))
    pvd[140:144] = struct.pack("<I", 18 + offset)
    pvd[148:152] = struct.pack(">I", 19 + offset)
    pvd[156:190] = record(b"\0", root_lba + offset, S, True)
    pvd[881] = 1
    put(16, bytes(pvd))
    put(17, b"\xffCD001\x01")
    return bytes(img)


def to_raw(img, first_lba, mode=2):
    """Cooked 2048-byte sectors -> raw 2352 (sync, MSF header, data)."""
    out = bytearray()
    for i in range(len(img) // S):
        lba = first_lba + i + 150
        m, s, f = lba // (60 * 75), (lba // 75) % 60, lba % 75
        bcd = lambda v: (v // 10) << 4 | v % 10
        head = bytes([0] + [0xFF] * 10 + [0]) + bytes([bcd(m), bcd(s), bcd(f), mode])
        if mode == 2:
            sec = head + bytes(8) + img[i * S:(i + 1) * S] + bytes(280)
        else:
            sec = head + img[i * S:(i + 1) * S] + bytes(288)
        out += sec
    return bytes(out)
