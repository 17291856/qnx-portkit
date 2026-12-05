#!/bin/bash
# Fetch upstream rt-tests v2.11, apply the QNX patch, and build cyclictest for QNX SDP 8.0.
# Usage: source ~/qnx800/qnxsdp-env.sh && ./build-qnx.sh [x86_64|aarch64le]
set -euo pipefail
ARCH="${1:-x86_64}"
case "$ARCH" in
  x86_64)    VARIANT=gcc_ntox86_64 ;;
  aarch64le) VARIANT=gcc_ntoaarch64le ;;
  *) echo "arch must be x86_64 or aarch64le"; exit 2 ;;
esac
HERE="$(cd "$(dirname "$0")" && pwd)"
UP="$HERE/upstream"
OUT="$HERE/build-$ARCH"
: "${QNX_TARGET:?source qnxsdp-env.sh first}"

if [ ! -d "$UP/.git" ]; then
  git clone https://git.kernel.org/pub/scm/utils/rt-tests/rt-tests.git "$UP"
fi
git -C "$UP" checkout -q v2.11 2>/dev/null || git -C "$UP" checkout -q 62da2be   # rt-tests v2.11
git -C "$UP" checkout -q .
git -C "$UP" apply "$HERE/patches/0001-qnx-port-cyclictest.patch"

mkdir -p "$OUT"
SRC="$UP/src"
FLAGS="-V$VARIANT -D_QNX_SOURCE -DVERSION=2.11 -include $HERE/compat/qnx-compat.h -I$HERE/compat -I$SRC/include -I$SRC/cyclictest -O2 -Wall"
for f in cyclictest/cyclictest lib/rt-utils lib/rt-error lib/rt-numa lib/rt-get_cpu lib/histogram; do
  qcc $FLAGS -c "$SRC/$f.c" -o "$OUT/$(basename $f).o"
done
qcc -V$VARIANT -o "$OUT/cyclictest" "$OUT"/*.o -lm
file "$OUT/cyclictest"
