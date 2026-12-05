"""Rule database: Linux-specific constructs and QNX porting guidance.

Each rule: id, regex, severity (blocker / warn / info), title, advice.
Advice is a starting point. When a QNX SDP sysroot is supplied (--sysroot),
portcheck greps the real QNX headers for the symbol and reports whether it
exists, so the tool does not depend on this table being perfectly accurate.
"""
import re

R = lambda id, pat, sev, title, advice, sym=None: dict(
    id=id, rx=re.compile(pat), sev=sev, title=title, advice=advice, sym=sym)

RULES = [
    R("epoll", r"\b(epoll_create1?|epoll_ctl|epoll_wait|epoll_pwait)\b|<sys/epoll\.h>", "blocker",
      "epoll event loop",
      "Replace with poll()/select(), or use a portable loop library (libuv, libevent). "
      "Native QNX alternatives: ionotify()/MsgReceive() with pulses.", "epoll_create"),
    R("inotify", r"\binotify_(init1?|add_watch|rm_watch)\b|<sys/inotify\.h>", "blocker",
      "inotify file watching",
      "No direct equivalent. Fall back to periodic stat() polling or a resource-manager based notifier.", "inotify_init"),
    R("eventfd", r"\beventfd(_read|_write)?\s*\(|<sys/eventfd\.h>", "blocker",
      "eventfd wakeup primitive",
      "Replace with a pipe() pair or a pulse/channel (MsgSendPulse).", "eventfd"),
    R("signalfd", r"\bsignalfd\s*\(|<sys/signalfd\.h>", "blocker",
      "signalfd", "Use sigwait()/sigwaitinfo() in a dedicated thread.", "signalfd"),
    R("timerfd", r"\btimerfd_(create|settime|gettime)\b|<sys/timerfd\.h>", "blocker",
      "timerfd", "Use timer_create() with SIGEV_PULSE / SIGEV_THREAD notification.", "timerfd_create"),
    R("fanotify", r"\bfanotify_(init|mark)\b|<sys/fanotify\.h>", "blocker",
      "fanotify", "No equivalent; redesign or disable the feature.", "fanotify_init"),
    R("memfd", r"\bmemfd_create\s*\(", "blocker",
      "memfd_create", "Use shm_open() with a unique name, then shm_unlink().", "memfd_create"),
    R("futex", r"\bSYS_futex\b|\b__NR_futex\b|<linux/futex\.h>", "blocker",
      "raw futex syscall", "Use pthread mutex/condvar or sync primitives.", None),
    R("syscall", r"\bsyscall\s*\(\s*(SYS_|__NR_)", "blocker",
      "raw Linux syscall()", "Linux syscall numbers do not exist on QNX. Use the POSIX/QNX API.", None),
    R("linux_hdr", r"#\s*include\s*<linux/[^>]+>", "blocker",
      "<linux/...> kernel header", "Not available on QNX. Find the POSIX header or QNX equivalent.", None),
    R("netlink", r"\bAF_NETLINK\b|\bNETLINK_\w+\b|<linux/netlink\.h>", "blocker",
      "netlink sockets", "Use QNX io-sock / ioctl / getifaddrs() based interfaces.", None),
    R("prctl", r"\bprctl\s*\(|<sys/prctl\.h>", "warn",
      "prctl()", "Thread naming: pthread_setname_np(). Others have no equivalent.", "prctl"),
    R("affinity", r"\b(sched_setaffinity|pthread_setaffinity_np|CPU_SET|cpu_set_t)\b", "warn",
      "CPU affinity", "Use ThreadCtl(_NTO_TCTL_RUNMASK, ...) (runmask) on QNX.", "sched_setaffinity"),
    R("accept4", r"\b(accept4|pipe2|dup3)\s*\(", "warn",
      "accept4/pipe2/dup3 flag variants", "Use accept()/pipe()/dup2() followed by fcntl(FD_CLOEXEC/O_NONBLOCK).", "accept4"),
    R("splice", r"\b(sendfile|splice|tee|vmsplice|copy_file_range)\s*\(", "warn",
      "zero-copy file syscalls", "Fall back to read()/write() loops.", "sendfile"),
    R("proc", r"[\"']/proc/[^\"']*[\"']", "warn",
      "/proc filesystem access", "QNX /proc layout differs (per-PID dirs with devctl). Use sysconf(), getrusage() or devctl(DCMD_PROC_*).", None),
    R("sysfs", r"[\"']/sys/[^\"']*[\"']", "warn",
      "/sys filesystem access", "No sysfs on QNX. Use the relevant resource manager or hwinfo.", None),
    R("getrandom", r"\bgetrandom\s*\(|<sys/random\.h>", "info",
      "getrandom()", "Check availability in your SDP version; otherwise read /dev/random or use arc4random_buf().", "getrandom"),
    R("o_path", r"\bO_(PATH|TMPFILE|DIRECT)\b", "warn",
      "Linux-only open() flags", "Remove the flag or emulate with mkstemp()/regular open().", None),
    R("mremap", r"\b(mremap|remap_file_pages|MAP_HUGETLB|MAP_POPULATE)\b", "warn",
      "Linux-only mmap features", "Use plain mmap()/munmap().", "mremap"),
    R("clone", r"\b(clone|unshare|setns)\s*\(|\bCLONE_NEW\w+\b", "blocker",
      "namespaces / clone()", "No Linux namespaces on QNX. Use fork()/posix_spawn(); redesign isolation.", None),
    R("tcp_linux", r"\b(TCP_CORK|TCP_QUICKACK|SO_REUSEPORT|MSG_ZEROCOPY|SO_BUSY_POLL)\b", "info",
      "Linux socket options", "Guard with #ifdef; behaviour differs or option may be missing.", None),
    R("endian_linux", r"<endian\.h>|\b(le|be)(16|32|64)toh\b", "info",
      "<endian.h> helpers", "Use <gulliver.h> (ENDIAN_LE32 etc.) or guard with feature tests.", None),
]

# "#ifdef __linux__" without any QNX branch
LINUX_GUARD = re.compile(r"#\s*if(?:def|ndef)?\b[^\n]*__linux__")
QNX_GUARD = re.compile(r"__QNX__|__QNXNTO__")

BUILD_FILES = {
    "CMakeLists.txt": "CMake: cross-compile with the QNX toolchain file "
                      "(set CMAKE_SYSTEM_NAME=QNX; compiler qcc/q++ with -V<variant>).",
    "Makefile": "Make: build with `make CC=qcc CXX=q++ ...` after sourcing qnxsdp-env.",
    "configure.ac": "Autotools: run ./configure --host=x86_64-pc-nto-qnx8.0.0 (or aarch64) with SDP env set.",
    "configure": "Autotools: run ./configure --host=<qnx triplet> with SDP env set.",
    "meson.build": "Meson: provide a cross file pointing at qcc/q++.",
}

SRC_EXT = {".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh", ".hxx", ".inl"}
