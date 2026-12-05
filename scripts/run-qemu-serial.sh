#!/bin/bash
# Boot the QNX image in QEMU (serial console, no bridge/network needed) and run shell commands in it.
# Usage: scripts/run-qemu-serial.sh [-d IMGDIR] [-t SECONDS_PER_CMD] "command 1" "command 2" ...
# Prints the console output. Uses KVM when /dev/kvm is writable, otherwise slower software emulation.
# Note: QNX's own `mkqnximage --run` needs a network bridge; this script avoids it.
set -u
IMG="$HOME/qnximg"; GAP=8
while getopts "d:t:" o; do case $o in d) IMG=$OPTARG;; t) GAP=$OPTARG;; *) exit 2;; esac; done
shift $((OPTIND-1))
cd "$IMG" || exit 1
[ -w /dev/kvm ] && CPU="-enable-kvm -cpu host" || CPU="-cpu max"
IN=$(mktemp -u); LOG=$(mktemp); mkfifo "$IN"
TOTAL=$(( 25 + GAP * ($# + 1) + 10 ))
( sleep 22; for c in "$@" "echo ---DONE---"; do echo "$c"; sleep "$GAP"; done; sleep 2 ) > "$IN" &
timeout "$TOTAL" qemu-system-x86_64 -smp 2 $CPU -m 1G -nographic -serial mon:stdio \
  -kernel output/ifs.bin -drive file=output/disk-qemu.vmdk,if=ide,id=drv0 \
  -object rng-random,filename=/dev/urandom,id=rng0 -device virtio-rng-pci,rng=rng0 \
  < "$IN" > "$LOG" 2>&1
sed 's/\x1b\[[0-9;]*[A-Za-z]//g' "$LOG" | tr -d '\r' | sed -n '/Startup complete/,$p'
rm -f "$IN" "$LOG"
