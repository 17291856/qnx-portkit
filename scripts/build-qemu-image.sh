#!/bin/bash
# Build a QNX 8.0 QEMU disk image that contains your binaries.
# Usage: source ~/qnx800/qnxsdp-env.sh && scripts/build-qemu-image.sh [-d IMGDIR] [-a x86_64|aarch64le] BINARY...
# Each BINARY ends up as /system/bin/<basename> inside the image.
set -euo pipefail
IMG="$HOME/qnximg"; ARCH=x86_64
while getopts "d:a:" o; do case $o in d) IMG=$OPTARG;; a) ARCH=$OPTARG;; *) exit 2;; esac; done
shift $((OPTIND-1))
: "${QNX_TARGET:?source qnxsdp-env.sh first}"
[ $# -ge 1 ] || { echo "usage: $0 [-d imgdir] [-a arch] BINARY..."; exit 2; }
mkdir -p "$IMG/local/snippets" && cd "$IMG"
: > local/snippets/system_files.custom
for b in "$@"; do
  echo "[perms=755] bin/$(basename "$b")=$(readlink -f "$b")" >> local/snippets/system_files.custom
done
cat local/snippets/system_files.custom
mkqnximage --type=qemu --arch="$ARCH" --noprompt --force --clean --build | tail -3
echo "image: $IMG/output"
