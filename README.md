# Retro Shelf

<img src="icon.png" width="128" alt="">

Puts your games on the drives and SD cards of console loaders, the way
each loader wants them, with their info and art where each loader looks
for it, and our themes; checks every game against RetroAchievements. One
app in its own window, a tab per console. Choose a drive or card and it
shows the games already there, with cover, description, players,
controllers and their RetroAchievements status. Drives are only looked
at, never formatted or wiped.

| Tab | Where the games go | What it does |
|---|---|---|
| Wii & GameCube | USB Loader GX's drive, and the SD card | ISO, WBFS, RVZ, WIA, NKit → `wbfs/Title [ID6]/ID6.wbfs` (split for FAT32); GameCube → `games/Title [ID6]/game.iso` for Nintendont; the address of the computer running xeRAbora (our fork, with Wii support: [xerabora](https://github.com/croissantpigbear/xerabora)) into USB Loader GX RA's settings; installs or updates USB Loader GX RA itself, keeping settings, covers and themes |
| PS2 | The OPL folder (USB drive, or what UDPFS Server serves) | Add ISO/ZSO/CSO and CD games as BIN/CUE (made into ISO) to DVD/CD; rename, edit or fetch game info, check against Redump, compress to ZSO (this is OPL Library from udpfs-server) |
| N64 | The SummerCart64's SD card | ROMs as .z64 (v64/n64 turned around), and the n64ra menu |
| Dreamcast | GDEMU's SD card | GDI and CDI into numbered folders with `name.txt`; then GD MENU Card Manager's Save Changes rebuilds openMenu |

Info, art and themes per console:

| Tab | Info and art (where it goes) | Themes |
|---|---|---|
| Wii & GameCube | GameTDB: `wiitdb.xml` and 2D, 3D, full and disc art into `apps/usbloader_gx/` on the SD card | Trophy Night, Shelf, Gold Rush into `apps/usbloader_gx/theme/` |
| PS2 | PS2 OPL CFG Database and libretro for `CFG/<ID>.cfg`; covers (xlenore/ps2-covers), screenshots and title screens (libretro-thumbnails) into `ART/<ID>_COV/SCR/SCR2.jpg` | Trophy Night, Shelf into `THM/` |
| N64 | N64FlashcartMenu's metadata database into `menu/metadata/` | the n64ra menu in Trophy Night or Gold Rush |
| Dreamcast | openMenu's databases (BOX.DAT, ICON.DAT, META.DAT) into GD MENU Card Manager | Trophy Night, Gold Rush (Folders themes) into GD MENU Card Manager |

Each game gets a RetroAchievements verdict: **Supported** (RA knows this
dump), **Other version** (RA has the game, not this dump: it lists the
versions it supports), or **No set**. Retro Shelf computes the hash the
way rcheevos does for each console (`shelf/rahash.py`;
`tests/test_hashes.py` compares it with rcheevos itself) and looks it up
in RA's game list. It needs your RA username and Web API key (Settings);
a key saved by xeRAbora is used by itself.

A Wii WBFS written here keeps the part of the disc RetroAchievements'
hash reads (rcheevos takes each partition's data offset from the start
of the disc, which lands in the update partition), so the file hashes
as the disc does: no hash fix-ups needed for xeRAbora. The hash is checked
after writing and handed to xeRAbora.

![The Wii tab: the drive and SD card, and the games on them with covers and a RetroAchievements mark](docs/wii.png)

| | |
|---|---|
| ![A game's details beside the list](docs/details.png)<br>A game's details | ![Four games being added, one of them half written](docs/add.png)<br>Adding games: unpacked, checked and written |
| ![The PS2 tab with a library of games](docs/ps2.png)<br>The PS2 library | ![Three themes for USB Loader GX](docs/themes.png)<br>Our themes for USB Loader GX |

The games in the pictures are made up.

It has no games and gets none: you bring your own. Not affiliated with
RetroAchievements, Nintendo, Sony, Sega or the makers of the loaders.

## Downloads

Mac (Intel and Apple silicon) and Windows, with Python inside: see
[Releases](https://github.com/croissantpigbear/retro-shelf/releases). Neither
is signed by Apple or Microsoft; the read-me in each zip says how to open it
the first time. They unpack RVZ, WIA and NKit themselves, with `nodtool` and
`nkit2iso` (`vendor/tools/`). Before macOS 12, RVZ and WIA need
[Dolphin](https://dolphin-emu.org) installed instead.

## From source

    python3 retro_shelf.pyw            # needs Python 3.10+, lz4 for ZSO

    ./build.sh                         # dist/Retro-Shelf-mac.zip, dist/Retro-Shelf-windows.zip

## Layout

- `retro_shelf.pyw`: starts the server (127.0.0.1 only) and the app's
  window (pywebview), or the browser without it.
- `shelf/server.py`: the page's requests; `shelf/common.py`: drives, file
  systems, settings, the job runner.
- `shelf/wii.py`, `ps2.py`, `n64.py`, `dc.py`: one per tab.
- `shelf/loader.py` and `shelf/data/loader/`: USB Loader GX RA, and putting it
  on the SD card. To bring a new version, copy its `boot.dol`, `icon.png` and
  `meta.xml` there.
- `shelf/rahash.py`: RetroAchievements hashes; `shelf/ra.py`: RA's Web API.
- `shelf/meta.py`: game info and art sources, cached; `shelf/themes.py`
  and `shelf/data/themes/`: our themes with their previews.
- `shelf/ps2lib/`: `game_info.py` and `zso_tool.py` from udpfs-server,
  `compressed_iso/` from rickgaiser/neutrino (AFL-3.0).
- `web/index.html`: the page.
- `tests/`: hash tests against rcheevos, a stand-in RA server, a small
  ISO 9660 writer for test discs.
- `tools/screenshots.py`: takes the pictures above (`docs/`).

## Licence

MIT; the parts by others keep theirs. [LICENSE](LICENSE) lists them.
