# Codelab: port a Linux C program to QNX 8.0 (and check it first)

You will install the free QNX SDP 8.0, boot QNX in QEMU, scan a real Linux project for porting blockers, port it,
and run it on QNX. Every command below was run for this guide on Windows 11 with WSL2 (Ubuntu 26.04).
Plan about 2 to 3 hours, mostly downloads.

**What you will have at the end:** `cyclictest` (the standard Linux real-time latency tool) running on QNX 8.0.

---

## 0. What you need

* A myQNX account and the free non-commercial licence for QNX SDP 8.0 (<https://www.qnx.com/products/everywhere/>).
* A Linux host. On Windows use **WSL2 with Ubuntu** (see step 1 for why).
* About 10 GB of free disk and an internet connection.

## 1. Install the SDK (and one Windows trap)

### 1.1 Get the licence

1. Create a myQNX account and confirm the e-mail.
2. On the *QNX Everywhere* page accept the QNX Development License Agreement and request the licence.
3. Open the myQNX **License Manager**, click **Accept License**, then in the *Users* column choose **Deploy**,
   enter your own account e-mail and **Save**. The row must say *Deployed*. If it still says "Click to deploy",
   the downloads in the next step reject your serial number.

### 1.2 Windows: use WSL, not the Windows installer

On Windows 11 with **Smart App Control** turned on, the Windows QNX Software Center cannot read your licence. It fails
with `UnsatisfiedLinkError ... LicenseManager.getLicenseDir()` and the installer reports "Cannot find anything in
local repository". The cause is that Windows refuses to load QNX's `activation.dll` and `qnxlm2.dll`
(`LoadLibrary` fails with Win32 error **4551**, "an Application Control policy has blocked this file").

Check it yourself in PowerShell:

```powershell
(Get-ItemProperty "HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy").VerifiedAndReputablePolicyState   # 1 = on
```

Turning Smart App Control off cannot be undone without reinstalling Windows, so install the **Linux** host tools
inside WSL instead; this guide does that.

### 1.3 Install Software Center and SDP in Linux/WSL

Download `qnx-setup-2.0.4-202501021438-linux.run` from the QNX Software Center page in your myQNX account
(it asks for your product serial and password). Then, in Ubuntu:

```sh
chmod +x qnx-setup-*-linux.run
./qnx-setup-*-linux.run -- --disable-auto-start         # accept the licence text when asked
CLT=$HOME/qnx/qnxsoftwarecenter/qnxsoftwarecenter_clt
```

Fetch the package metadata, sync/activate your licence key, and install SDP 8.0. Type your password when you run
this yourself; do not paste it into shared logs:

```sh
read -r -s -p "myQNX password: " PW; echo
"$CLT" -myqnx.user YOU@example.com -myqnx.password "$PW" -mirror
"$CLT" -myqnx.user YOU@example.com -myqnx.password "$PW" -syncLicenseKeys
"$CLT" -listLicenseKeys                                   # your key should say "Activated"
"$CLT" -myqnx.user YOU@example.com -myqnx.password "$PW" -installBaseline com.qnx.qnx800 -destination $HOME/qnx800
unset PW
```

Things that went wrong, in the order I hit them:

| Message | Fix |
|---|---|
| `-listAccessible`: `"allrepos" is null` | Needs an existing installation. Run `-mirror`, then `-installBaseline`. |
| `Cannot find anything in local repository, run with -mirrorBaseline first` | Run `-mirror` first. |
| `Missing requirement: ... com.qnx.qnx800.target` | `-mirrorBaseline` alone was not enough; use the full `-mirror`. |
| `License key is not activated` | Run `-syncLicenseKeys`; if the key list is empty add the key the error printed with `-addLicenseKey KEY`. |
| `Unknown argument: -myqnx` (PowerShell) | PowerShell splits `-myqnx.user` at the dot. Pass it in a quoted argument array, or use Bash. |

Check the install:

```sh
source ~/qnx800/qnxsdp-env.sh
echo "$QNX_TARGET"                    # .../qnx800/target/qnx
qcc -V 2>&1 | head                    # lists gcc_ntox86_64, gcc_ntoaarch64le, ...
```

## 2. Hello, QNX

```sh
cat > hello.c <<'EOF'
#include <stdio.h>
int main(void){ printf("Hello from QNX 8.0\n"); return 0; }
EOF
qcc -Vgcc_ntox86_64 -o hello hello.c && file hello
# hello: ELF 64-bit LSB pie executable, x86-64 ... interpreter /usr/lib/ldqnx-64.so.2
```

## 3. Boot QNX in QEMU

```sh
sudo apt-get install -y qemu-system-x86
scripts/build-qemu-image.sh ./hello                 # builds ~/qnximg and puts hello in /system/bin
scripts/run-qemu-serial.sh "uname -a" "hello"
```

Expected:

```
QNX noname 8.0.0 2026/10/30-09:10:05EDT x86pc x86_64
Hello from QNX 8.0
```

Notes learned the hard way:

* Files go into the image through `local/snippets/system_files.custom` (`[perms=755] bin/NAME=/host/path`),
  which lands in `/system/bin`. A `data_files.custom` entry built into the image but did not show up on `/data`.
* `mkqnximage --run` needs a network bridge, so the helper script starts QEMU directly with a serial console.
  The VM has no network in this mode.
* `/dev/kvm` makes the VM much faster. Without it `qemu` uses software emulation.

## 4. Scan a project before you port it

We will use `rt-tests` v2.11.

```sh
git clone --depth 1 --branch v2.11 https://git.kernel.org/pub/scm/utils/rt-tests/rt-tests.git
python3 -m portcheck rt-tests/src --sysroot "$QNX_TARGET"
```

Abridged output:

```
QNX portability report  (... source files)
Port readiness: 44/100 (blocked)   blockers=42 warnings=15 info=75
(symbols and headers verified against the QNX SDP)

[BLOCKER] header not found in the QNX SDK  x36
  fix: This header does not exist for QNX. Provide a shim (see --include-dir), guard the include with
       #ifndef __QNXNTO__, or use the POSIX equivalent.
  src/lib/rt-utils.c:22  #include <sys/syscall.h>
  src/include/rt-numa.h:5  #include <numa.h>
[BLOCKER] raw Linux syscall()  x4
[BLOCKER] linked library not found in the QNX SDK  x2
[INFO] CPU affinity  x73
  fix: Symbol found in the QNX SDP headers; likely supported. Verify behaviour. ...
```

How to read it:

* **blocker** means it will not compile or run as is.
* **info (symbol found in the QNX SDP headers)** means the SDK declares it. A table of Linux APIs would have
  flagged `epoll`, `eventfd` and friends as blockers; the check against your SDK downgrades them. "Declared" is not
  "behaves identically", so test them.
* Linux kernel-module files (`MODULE_LICENSE`, `<linux/module.h>`) are skipped: they run inside the kernel, not in user space.
* Hits inside blocks that `qcc` does not compile (for example `#ifdef __UCLIBC__`) are ignored and counted.

## 5. Port it

Tip: `--gen-shims DIR` writes the bundled porting-layer headers for the missing headers it found, so you do not
have to start from nothing:

```sh
python3 -m portcheck rt-tests/src --sysroot "$QNX_TARGET" --gen-shims ./compat
# Porting layer written to ./compat: numa.h, qnx-compat.h, sys/syscall.h
```

The port is a patch plus a porting layer, kept outside upstream:

```sh
examples/cyclictest/build-qnx.sh x86_64        # clones v2.11, applies the patch, builds with qcc
```

What each blocker needed:

| Blocker | Resolution |
|---|---|
| `sys/syscall.h` missing | Empty shim `compat/sys/syscall.h` |
| `numa.h` / libnuma | `compat/numa.h`: `numa_available()` returns -1, mask helpers, `numa_parse_cpustring_all` |
| `cpu_set_t`, `CPU_SET`, `sched_setaffinity`, `pthread_setaffinity_np` | `compat/qnx-compat.h`, built on `ThreadCtl(_NTO_TCTL_RUNMASK, mask)` |
| `SCHED_BATCH`, `SCHED_IDLE`, `SCHED_DEADLINE` | Defined to unused numbers; cyclictest only hands FIFO/RR/OTHER to the kernel |
| `gettid()` defined by the program | QNX already provides it (`<sys/process.h>`); patch removes the duplicate |
| `SIGEV_THREAD_ID` | `SIGEV_SIGNAL_THREAD` on QNX; the timer is created by the thread that waits on it |
| `RLIMIT_RTPRIO` | Does not exist on QNX; patch skips the rlimit check |

Re-scan the port, telling the scanner about your shims and which feature macro is off in your build:

```sh
python3 -m portcheck rt-tests/src/cyclictest --sysroot "$QNX_TARGET" \
  --include-dir examples/cyclictest/compat --include-dir rt-tests/src/include \
  --assume-undefined HAVE_LIBCPUPOWER_SUPPORT --compile-check --cflags=-DVERSION=2.11
# Port readiness: 98/100 (ready)   blockers=0 warnings=1 info=3
```

For ground truth, add `--compile-check`: the scanner then runs `qcc -fsyntax-only` on each C file. On the pristine
`cyclictest.c` it reports a real qcc error; on the port it reports none.

## 6. Run it on QNX

```sh
scripts/build-qemu-image.sh examples/cyclictest/build-x86_64/cyclictest
scripts/run-qemu-serial.sh "cyclictest --help | head -3" \
  "cyclictest --default-system -t1 -p80 -i1000 -l2000 -q"
```

A real run:

```
T: 0 (    2) P:80 I:1000 C:   2000 Min:    310 Act:  396 Avg:  414 Max:     930
```

`-n` (nanosleep) does not exist in v2.11, and `--default-system` stops cyclictest trying to write
`/dev/cpu_dma_latency`, which QNX does not have. The latencies are those of an emulated machine, and cyclictest
prints `High resolution timers not available`; do not quote them as QNX performance.

## 7. Where to go next

* Run the aarch64 build (`build-qnx.sh aarch64le`) on a Raspberry Pi 5 or an AArch64 QEMU image. It compiles, but I
  have not run it.
* Replace the `sched_getcpu()` stub so cyclictest reports the real CPU.
* Teach `portcheck` more rules (add a regex to `portcheck/rules.py` and, if possible, a probe symbol so it can
  verify against the SDK).
* Open the patch upstream, or turn the shims into a proper QNX port in the open-source ecosystem.

## Troubleshooting summary

| Symptom | Cause |
|---|---|
| Windows Software Center: "cannot contact the server" or `UnsatisfiedLinkError` | Smart App Control blocks the licence DLLs. Use WSL. |
| `Sorry, not a valid serial number/password` on a download | The licence is accepted but not **deployed** to your account. |
| `hello: cannot execute - No such file or directory` in QNX | The file name in the image is the basename you gave; call it by that name. |
| `mkqnximage --run` fails | It needs a network bridge. Use `scripts/run-qemu-serial.sh`. |
