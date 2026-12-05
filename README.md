# qnx-portkit

**Find out what blocks a Linux C/C++ project from running on QNX 8.0, check it against your actual QNX SDK, then port it.**

`qnx-portkit` has two parts:

| Part | What it is |
|---|---|
| [`portcheck/`](portcheck) | A zero-dependency Python scanner. It reads a C/C++ source tree and reports Linux-only code that will not build or run on QNX SDP 8.0. **It verifies its findings against your installed SDK headers**, so it does not guess. |
| [`examples/cyclictest/`](examples/cyclictest) | A real port of [`cyclictest`](https://git.kernel.org/pub/scm/utils/rt-tests/rt-tests.git) (rt-tests v2.11), the standard Linux real-time latency tool, to QNX 8.0 (x86_64 and aarch64le). It is the case study that `portcheck` was checked against. |

The step-by-step guide is in [`docs/codelab-port-to-qnx.md`](docs/codelab-port-to-qnx.md).

## Why

Most "will it port?" advice is a table of Linux APIs with no QNX equivalent. That table goes stale: QNX SDP 8.0
already declares `epoll`, `eventfd`, `timerfd`, `signalfd`, `memfd_create`, `accept4`, `pipe2`, `getrandom` and
`sys/inotify.h`, so a static table calls them blockers when they are not. `portcheck` asks the SDK instead.

It also understands `#if`/`#ifdef`: code inside `#ifdef __UCLIBC__` or `#ifdef __linux__` is not compiled by `qcc`,
so it is not reported.

## Quick start

Requires Python 3 (tested on 3.14, standard library only) and an installed QNX SDP 8.0 (see the codelab for installing it, including a Windows pitfall).

```sh
source ~/qnx800/qnxsdp-env.sh            # defines $QNX_TARGET
python3 -m portcheck /path/to/project --sysroot "$QNX_TARGET"
```

Options:

| Option | Meaning |
|---|---|
| `--sysroot DIR` | QNX target sysroot (`$QNX_TARGET`). Checks symbols and `#include <...>` against the real SDK headers. |
| `--include-dir DIR` | Extra header directory, for example your porting layer, so your shims count. Repeatable. |
| `--assume-undefined MACRO` | Treat a feature macro (for example `HAVE_LIBCPUPOWER_SUPPORT`) as off in your QNX build. Repeatable. |
| `--gen-shims DIR` | Write ready-made porting-layer headers (`qnx-compat.h`, `numa.h`, `sys/syscall.h`) into DIR for the missing headers it found. |
| `--compile-check [VARIANT]` | Ground truth: also runs `qcc -fsyntax-only` (default `gcc_ntox86_64`) on each C file and reports real compiler errors. |
| `--cflags="..."` | Extra flags for `--compile-check` (use the `=` form), e.g. `--cflags="-DVERSION=2.11"`. |
| `--html FILE` | Self-contained HTML report. |
| `--json FILE` | Write the full report as JSON. |

## Results on a real project

Scanning upstream `rt-tests` v2.11 and then the QNX-ported `cyclictest` (`src/cyclictest` only, with `--include-dir` for the porting layer,
`--assume-undefined HAVE_LIBCPUPOWER_SUPPORT` and `--compile-check --cflags=-DVERSION=2.11`):

| Target | Port readiness | Blockers | Warnings | Info |
|---|---|---|---|---|
| `rt-tests` as released | 43/100 (blocked) | 58 | 15 | 75 |
| `cyclictest` after the port | **98/100 (ready)** | 0 | 1 | 3 |

Readiness only charges for what still needs a change: each distinct problem costs points once, plus a small amount for how
widespread it is. "Info" items (the SDK declares the symbol) cost nothing; they need a test, not a change. The full
report for the ported tool is in [`docs/report-cyclictest-ported.html`](docs/report-cyclictest-ported.html).

The remaining warning is a read of `/proc/loadavg`, which simply fails to open on QNX at run time.

## The cyclictest port

The port is a small patch plus a header-only porting layer. Upstream is referenced, not forked.

```sh
source ~/qnx800/qnxsdp-env.sh
examples/cyclictest/build-qnx.sh x86_64     # or aarch64le
```

It fetches upstream v2.11, applies [`patches/0001-qnx-port-cyclictest.patch`](examples/cyclictest/patches/0001-qnx-port-cyclictest.patch)
(80 lines) and builds with `qcc`. What changed:

* `compat/qnx-compat.h`: `cpu_set_t`, `CPU_*`, `sched_[gs]etaffinity` and `pthread_setaffinity_np` built on QNX's
  `ThreadCtl(_NTO_TCTL_RUNMASK)`; the Linux-only `SCHED_BATCH`, `SCHED_IDLE` and `SCHED_DEADLINE` constants.
* `compat/numa.h`: a minimal libnuma shim (QNX has no libnuma). `numa_available()` returns -1 and node calls fall
  back to `malloc` and run masks.
* `compat/sys/syscall.h`: empty; satisfies the include, QNX has no Linux syscall numbers.
* The patch: uses QNX's own `gettid()`, replaces `SIGEV_THREAD_ID` with `SIGEV_SIGNAL_THREAD`, and skips the
  `RLIMIT_RTPRIO` check, which does not exist on QNX.

### Running it on QNX

`scripts/` boots a QNX 8.0 image in QEMU over the serial console (no network bridge needed):

```sh
scripts/build-qemu-image.sh examples/cyclictest/build-x86_64/cyclictest
scripts/run-qemu-serial.sh "cyclictest --default-system -t1 -p80 -i1000 -l2000 -q"
```

Output from a real run (QEMU, KVM unavailable, so software emulation):

```
QNX noname 8.0.0 2026/10/30-09:10:05EDT x86pc x86_64
T: 0 (    2) P:80 I:1000 C:   2000 Min:    310 Act:  396 Avg:  414 Max:     930
```

**Do not read these latency numbers as QNX performance.** They come from an emulated machine and cyclictest warns
`High resolution timers not available` there. The point of the run is that the ported tool executes on QNX 8.0.
Measure on real hardware for real numbers.

## Limits, stated plainly

* Verified on x86_64 under QEMU. The aarch64le build compiles but has not been run.
* `portcheck` checks that a symbol or header **exists** in the SDK. It does not prove the behaviour matches Linux.
* Its rule table is small (23 rules, plus checks for missing headers and `-l` libraries that are not in the SDK, such as `-lrt`, `-lpthread`, `-ldl`, `-lnuma`) and it does not parse C: it reads text and `#if` lines. Unknown macros
  are assumed possibly active. `--compile-check` fills that gap by asking `qcc` itself; on pristine `cyclictest.c` it reports a real compile error, and on the ported one it reports none.
* The shims are minimal. `pthread_setaffinity_np` only works on the calling thread, the run mask covers 32 CPUs,
  and `sched_getcpu()` returns 0. Not all cyclictest options are exercised.
* QNX has no `RLIMIT_RTPRIO`; real-time priority is governed by process abilities, so priority changes may need
  to be granted in your system configuration.

## Licence

`portcheck/`, `scripts/` and `docs/` are MIT ([`LICENSE`](LICENSE)). `examples/cyclictest/` is GPL-2.0-or-later
(see [`examples/cyclictest/LICENSE`](examples/cyclictest/LICENSE)) because it is a derivative of rt-tests.
QNX SDP is a trademark and product of BlackBerry QNX; it is installed separately under the QNX non-commercial licence.
