"""USB Loader GX RA onto a card: python3 tests/test_loader.py"""
import os, sys, tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from shelf import loader

OLD_META = b'<app version="1"><name>USB Loader GX</name><version>4.0 r1283</version><arguments><arg>--ios=251</arg><arg>--sdmode=1</arg></arguments></app>'


def put(d, f, data):
    p = os.path.join(d, f)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb").write(data)


def tree(d):
    return {os.path.relpath(os.path.join(r, f), d): open(os.path.join(r, f), "rb").read() for r, _, fs in os.walk(d) for f in fs}


A = "apps/usbloader_gx/"
ours = {f: open(os.path.join(loader.SRC, f), "rb").read() for f in loader.FILES}
with tempfile.TemporaryDirectory() as sd:                   # an empty card
    assert loader.status(sd)["state"] == "none"
    loader.install(sd)
    assert tree(sd) == {A + f: ours[f] for f in ours} and loader.status(sd)["state"] == "current" and not loader.status(sd)["kept"]
with tempfile.TemporaryDirectory() as sd:                   # an ordinary one, with a user's things
    for f, b in (("boot.dol", b"stock"), ("meta.xml", OLD_META), ("GXGlobal.cfg", b"cfg"), ("images/RMCE01.png", b"art"), ("theme/X.them", b"t")):
        put(sd, A + f, b)
    before = tree(sd)
    assert loader.status(sd)["state"] == "stock" and loader.status(sd)["version"] == "4.0 r1283"
    loader.install(sd)
    t = tree(sd); st = loader.status(sd)
    assert st["state"] == "current" and st["kept"] == "4.0 r1283", st
    assert all(t[k] == v for k, v in before.items() if k not in (A + "boot.dol", A + "meta.xml"))
    assert t[A + "before-ra/boot.dol"] == b"stock" and t[A + "before-ra/meta.xml"] == OLD_META
    assert b"--ios=251" in t[A + "meta.xml"] and b"disabled" not in t[A + "meta.xml"].split(b"-->")[-1] and st["new"].encode() in t[A + "meta.xml"]
    loader.restore(sd)
    assert loader.status(sd)["state"] == "stock" and tree(sd)[A + "boot.dol"] == b"stock" and not loader.status(sd)["kept"]
for word, version, want in ((b"RAServerIP", b"4.0 r1283-ra9", "older"), (b"WiiboraPC", b"4.0 r1283", "older"), (b"RAServerIP", b"4.0 r1283-ra99", "newer")):
    with tempfile.TemporaryDirectory() as sd:
        put(sd, A + "boot.dol", b"x" + word); put(sd, A + "meta.xml", OLD_META.replace(b"4.0 r1283", version))
        assert loader.status(sd)["state"] == want
        try:
            loader.install(sd); assert want == "older" and loader.status(sd)["state"] == "current" and not loader.status(sd)["kept"]
        except RuntimeError:
            assert want == "newer" and tree(sd)[A + "boot.dol"] == b"x" + word
    # no leftovers
print("ok")
