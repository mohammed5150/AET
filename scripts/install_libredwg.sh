#!/usr/bin/env bash
# Build GNU LibreDWG (dwg2dxf, dxf2dwg) from the pinned, checksummed release.
# Ubuntu has no package for it. Usage: scripts/install_libredwg.sh PREFIX
# Then put PREFIX/bin on PATH, or set DWG2DXF to PREFIX/bin/dwg2dxf.
set -euo pipefail

VERSION=0.15
SHA256=0be320387464f1ef272cd0fdfe89ef3cebe2f9e01de53371a98e4baf6e7784ac

prefix=${1:?usage: scripts/install_libredwg.sh PREFIX}
mkdir -p "$prefix"
prefix=$(cd "$prefix" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"

archive="libredwg-$VERSION.tar.xz"
curl -fsSL --retry 3 -o "$archive" "https://ftp.gnu.org/gnu/libredwg/$archive" ||
  curl -fsSL --retry 3 -o "$archive" "https://mirrors.kernel.org/gnu/libredwg/$archive"
echo "$SHA256  $archive" | sha256sum --check --quiet
tar -xf "$archive"
cd "libredwg-$VERSION"

# -O1 keeps the build short; conversion speed does not matter here.
./configure --prefix="$prefix" --disable-bindings --disable-shared \
  --disable-docs --disable-werror CFLAGS="-O1" >configure.out
make -j"$(nproc)" >make.out 2>&1 || { tail -40 make.out; exit 1; }
make install >install.out 2>&1 || { tail -40 install.out; exit 1; }
"$prefix/bin/dwg2dxf" --version
