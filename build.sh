#!/bin/bash
# Builds the two downloads, each with its own Python (python-build-standalone)
# and its own window (pywebview: WebKit on a Mac, Edge WebView2 on Windows):
#   dist/Retro-Shelf-windows.zip   Retro Shelf.exe + app\ + python\
#   dist/Retro-Shelf-mac.zip       Retro Shelf.app (Intel + Apple silicon)
# Needs bash, curl, tar, zip, unzip. The Windows launcher is rebuilt when
# x86_64-w64-mingw32-gcc is installed; the Mac launcher with clang on a
# Mac, or zig and (llvm-)lipo elsewhere. On a Mac the app is signed ad hoc
# with codesign (Apple silicon runs nothing unsigned); elsewhere with
# rcodesign when installed, or sign it on the Mac:
#   codesign --force --deep --sign - "Retro Shelf.app"
set -e
cd "$(dirname "$0")"
PBS_TAG=20261021
PY_VER=3.12.15
BASE="https://github.com/astral-sh/python-build-standalone/releases/download/$PBS_TAG"
CACHE=.cache; mkdir -p "$CACHE"
rm -rf dist build && mkdir -p dist build

fetch() { # target triple -> cached tarball path
  local f="cpython-$PY_VER+$PBS_TAG-$1-install_only_stripped.tar.gz"
  [ -s "$CACHE/$f" ] || curl -fL --retry 3 -o "$CACHE/$f" "$BASE/${f//+/%2B}"
  echo "$CACHE/$f"
}
prune() { # python root, stdlib dir
  rm -rf "$2"/test "$2"/idlelib "$2"/ensurepip "$2"/turtledemo "$2"/lib2to3 "$2"/tkinter/test \
         "$2"/site-packages/pip* "$1"/include "$1"/share "$1"/libs "$1"/Scripts
  rm -f "$1"/bin/pip* "$1"/bin/idle* "$1"/bin/pydoc* "$1"/bin/2to3*
  find "$1" -name __pycache__ -type d -prune -exec rm -rf {} +
}
APPFILES=(retro_shelf.pyw shelf web LICENSE README.md)
LZ4=4.4.5
wheel() { # platform tag, site-packages dir: lz4 (ZSO), Pillow (art), pywebview and what it
          # needs for the app's own window (vendor/wheels, from PyPI)
  local w=(vendor/wheels/lz4-$LZ4-cp312-cp312-$1.whl)
  [ -f "${w[0]}" ] || { echo "missing ${w[0]}"; exit 1; }
  mkdir -p "$2"
  for f in "${w[0]}" vendor/wheels/$1/*.whl vendor/wheels/any/*.whl; do
    case "$1:$(basename "$f")" in
      mac*:pythonnet*|mac*:clr_loader*|mac*:pycparser*) continue ;;  # Windows only
    esac
    (cd "$2" && unzip -qo "$OLDPWD/$f")
  done
}
copyapp() { # destination
  cp -R "${APPFILES[@]}" "$1/"
  find "$1" -name __pycache__ -type d -prune -exec rm -rf {} +
}

tools() { # mac or win, destination: what unpacks RVZ, WIA and NKit
  mkdir -p "$2"; cp vendor/tools/$1/* vendor/tools/LICENSE-* "$2/"
}

# ---- Windows
if command -v x86_64-w64-mingw32-gcc >/dev/null; then
  (cd windows && x86_64-w64-mingw32-windres res.rc -O coff -o ../build/res.o)
  x86_64-w64-mingw32-gcc -O2 -municode -mwindows -s -Wl,--no-insert-timestamp -o "windows/Retro Shelf.exe" windows/launcher.c build/res.o
fi
W="build/win/Retro Shelf"; mkdir -p "$W/app"
tar xzf "$(fetch x86_64-pc-windows-msvc)" -C "$W"
prune "$W/python" "$W/python/Lib"
wheel win_amd64 "$W/python/Lib/site-packages"
copyapp "$W/app"
cp "windows/Retro Shelf.exe" windows/README.txt "$W/"
tools win "$W/app/shelf/bin"
(cd build/win && zip -qr ../../dist/Retro-Shelf-windows.zip "Retro Shelf" -x '*.DS_Store')

# ---- Mac
L="macos/app-template/Contents/MacOS/Retro Shelf"
if [ "$(uname)" = Darwin ]; then
  clang -O2 -arch arm64 -arch x86_64 -mmacosx-version-min=10.15 -Wl,-headerpad_max_install_names -o "$L" macos/launcher.c
else
  ZIG=""; command -v zig >/dev/null && ZIG=zig
  [ -z "$ZIG" ] && python3 -m ziglang version >/dev/null 2>&1 && ZIG="python3 -m ziglang"
  LIPO=$(command -v lipo || command -v llvm-lipo || ls /usr/bin/llvm-lipo-* 2>/dev/null | head -1)
  if [ -n "$ZIG" ] && [ -n "$LIPO" ]; then
    $ZIG cc -target aarch64-macos.11.0 -O2 -Wl,-headerpad_max_install_names -o build/l-arm64 macos/launcher.c
    $ZIG cc -target x86_64-macos.10.15 -O2 -Wl,-headerpad_max_install_names -o build/l-x86_64 macos/launcher.c
    "$LIPO" -create build/l-arm64 build/l-x86_64 -output "$L"
  fi
fi
[ -f "$L" ] || { echo "no Mac launcher: build on a Mac, or install zig and llvm-lipo"; exit 1; }
APP="build/mac/Retro Shelf.app"; mkdir -p build/mac
cp -R macos/app-template "$APP"
mkdir -p "$APP/Contents/Resources/app"
for arch in x86_64 aarch64; do
  mkdir -p "$APP/Contents/Resources/python-$arch"
  tar xzf "$(fetch $arch-apple-darwin)" -C "$APP/Contents/Resources/python-$arch" --strip-components=1
  prune "$APP/Contents/Resources/python-$arch" "$APP/Contents/Resources/python-$arch/lib/python3.12"
  if [ $arch = x86_64 ]; then tag=macosx_10_13_x86_64; else tag=macosx_11_0_arm64; fi
  wheel $tag "$APP/Contents/Resources/python-$arch/lib/python3.12/site-packages"
done
copyapp "$APP/Contents/Resources/app"
tools mac "$APP/Contents/Resources/app/shelf/bin"
chmod +x "$APP/Contents/MacOS/Retro Shelf"
cp "macos/READ ME.txt" build/mac/
if command -v codesign >/dev/null; then
  codesign --force --deep --sign - "$APP"
elif command -v rcodesign >/dev/null; then
  rcodesign sign "$APP" >build/sign.log 2>&1 || { tail -5 build/sign.log; exit 1; }
else
  echo "note: Retro Shelf.app is not signed here; sign it on the Mac (see the top of this file)"
fi
(cd build/mac && zip -qry ../../dist/Retro-Shelf-mac.zip "Retro Shelf.app" "READ ME.txt" -x '*.DS_Store')
rm -rf build
ls -l dist
