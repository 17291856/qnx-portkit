import json, os, re, sys, argparse, shutil, subprocess, shlex
from collections import Counter, defaultdict
from .rules import RULES, LINUX_GUARD, QNX_GUARD, BUILD_FILES, SRC_EXT

SKIP_DIRS = {".git", "build", "node_modules", "third_party", "vendor", ".svn", "upstream"}
WEIGHT = {"blocker": 10, "warn": 3, "info": 1}

# ---------------------------------------------------------------- preprocessor model
# Truth table of predefined macros when compiling with qcc for QNX Neutrino.
QNX_DEFINED = {"__QNX__", "__QNXNTO__", "__unix__", "__unix", "__GNUC__", "__STDC__", "__x86_64__", "__aarch64__"}
QNX_UNDEFINED = {"__linux__", "__linux", "linux", "__gnu_linux__", "__UCLIBC__", "__GLIBC__", "__GLIBC_MINOR__",
                 "__ANDROID__", "__BIONIC__", "_WIN32", "__APPLE__", "__FreeBSD__", "__NetBSD__", "__OpenBSD__",
                 "__sun", "__CYGWIN__", "__MINGW32__", "PTHREAD_BIONIC"}


USER_UNDEFINED = set()


def _defined(name):
    if name in USER_UNDEFINED:
        return False
    if name in QNX_DEFINED:
        return True
    if name in QNX_UNDEFINED:
        return False
    return None  # unknown: depends on the build, treat as maybe-active


def _eval(expr):
    """Three-valued evaluation of a #if expression. True / False / None (unknown)."""
    e = expr.strip()
    e = re.sub(r"defined\s*\(\s*(\w+)\s*\)", lambda m: "D:" + m.group(1), e)
    e = re.sub(r"defined\s+(\w+)", lambda m: "D:" + m.group(1), e)
    toks = re.findall(r"D:\w+|\|\||&&|!|\(|\)|\w+", e)
    pos = 0

    def peek():
        return toks[pos] if pos < len(toks) else None

    def nxt():
        nonlocal pos
        pos += 1
        return toks[pos - 1]

    def l_or():
        v = l_and()
        while peek() == "||":
            nxt(); w = l_and()
            v = True if (v is True or w is True) else (None if (v is None or w is None) else False)
        return v

    def l_and():
        v = l_not()
        while peek() == "&&":
            nxt(); w = l_not()
            v = False if (v is False or w is False) else (None if (v is None or w is None) else True)
        return v

    def l_not():
        if peek() == "!":
            nxt(); v = l_not()
            return None if v is None else (not v)
        return atom()

    def atom():
        t = nxt() if peek() is not None else None
        if t is None:
            return None
        if t == "(":
            v = l_or()
            if peek() == ")":
                nxt()
            return v
        if t.startswith("D:"):
            return _defined(t[2:])
        if re.fullmatch(r"\d+", t):
            return int(t) != 0
        return None

    try:
        return l_or()
    except Exception:
        return None


def active_mask(lines):
    """For each line: False if it is certainly compiled out on QNX, else True."""
    stack = []          # entries: [parent_active, taken_any, cond_value]
    out = []
    cur = True
    for line in lines:
        m = re.match(r"\s*#\s*(ifdef|ifndef|if|elif|else|endif)\b(.*)", line)
        if not m:
            out.append(cur)
            continue
        d, rest = m.group(1), m.group(2)
        if d in ("ifdef", "ifndef"):
            name = rest.split()[0] if rest.split() else ""
            v = _defined(name)
            if d == "ifndef" and v is not None:
                v = not v
            stack.append([cur, v is True, v])
            cur = cur and (v is not False)
        elif d == "if":
            v = _eval(re.sub(r"/\*.*?\*/|//.*", "", rest))
            stack.append([cur, v is True, v])
            cur = cur and (v is not False)
        elif d == "elif" and stack:
            parent, taken, _ = stack[-1]
            v = _eval(re.sub(r"/\*.*?\*/|//.*", "", rest))
            if taken:
                cur = False
            else:
                cur = parent and (v is not False)
                stack[-1][1] = v is True
        elif d == "else" and stack:
            parent, taken, _ = stack[-1]
            cur = parent and not taken
        elif d == "endif" and stack:
            cur = stack.pop()[0]
        out.append(cur if d != "endif" else cur)
    return out


# ---------------------------------------------------------------- headers
INC_RX = re.compile(r'^\s*#\s*include\s*<([^>]+)>')
CPP_STD = re.compile(r"^[a-z_]+$")      # <vector>, <cstdio> ...


def build_header_index(root, sysroot, extra_dirs):
    inc = set()
    dirs = []
    if sysroot:
        d = os.path.join(sysroot, "usr", "include")
        dirs.append(d if os.path.isdir(d) else sysroot)
    dirs += extra_dirs or []
    for base in dirs:
        for d, _, fs in os.walk(base):
            for f in fs:
                inc.add(os.path.relpath(os.path.join(d, f), base).replace("\\", "/"))
    # project-local headers may be included with <...> too
    local = set()
    for d, _, fs in os.walk(root):
        for f in fs:
            if f.endswith((".h", ".hpp", ".hh")):
                local.add(f)
    return inc, local


# ---------------------------------------------------------------- scoring
def readiness(findings):
    """0-100 'port readiness'. Only what still blocks or needs work costs points.
    Each distinct problem (rule) is charged once, plus a small logarithmic charge for how widespread it is.
    Info items (symbol exists in the SDK) cost nothing: they only need a test, not a change."""
    import math
    groups = Counter(x["rule"] for x in findings if x["sev"] != "info")
    sev = {x["rule"]: x["sev"] for x in findings}
    penalty = 0.0
    for rule, n in groups.items():
        base = 10 if sev[rule] == "blocker" else 2
        penalty += base + (2.0 if sev[rule] == "blocker" else 1.0) * math.log2(n)
    score = max(0, round(100 - penalty))
    nb = sum(1 for r in groups if sev[r] == "blocker")
    verdict = "ready" if nb == 0 and score >= 90 else ("needs-work" if score >= 60 else "blocked")
    return score, verdict



# ---------------------------------------------------------------- linked libraries
LIB_RX = re.compile(r"(?<![\w-])-l([A-Za-z0-9_+.]+)")
LIB_FILES = {"Makefile", "CMakeLists.txt", "meson.build", "configure.ac", "Makefile.am", "Makefile.in"}


def sysroot_libs(sysroot):
    names = set()
    for d, _, fs in os.walk(sysroot):
        if os.path.basename(d) not in ("lib", "dll") and "/lib" not in d.replace("\\", "/"):
            continue
        for f in fs:
            m = re.match(r"lib(.+?)\.(?:so|a)(?:\.|$)", f)
            if m:
                names.add(m.group(1))
    return names


def scan_libs(root, sysroot):
    out = []
    libs = sysroot_libs(sysroot)
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        for f in files:
            if f not in LIB_FILES and not f.endswith(".mk"):
                continue
            path = os.path.join(d, f)
            try:
                text = open(path, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            lines = text.splitlines()
            for ln, line in enumerate(lines, 1):
                if line.lstrip().startswith("#"):
                    continue
                for m in LIB_RX.finditer(line):
                    name = m.group(1)
                    built_here = re.search(r"lib" + re.escape(name) + r"\.(?:a|so)", text)   # library this project builds itself
                    if name not in libs and name not in ("c", "m") and not built_here:
                        out.append(dict(rule="missing_lib", sev="blocker", title="linked library not found in the QNX SDK",
                                        advice=f"-l{name} has no lib{name}.so/.a in the QNX sysroot. On QNX, POSIX real-time, "
                                               "threads and dl functions live in libc: drop -lrt/-lpthread/-ldl; provide or "
                                               "port other libraries, or make the dependency optional.",
                                        file=os.path.relpath(path, root).replace("\\", "/"), line=ln, code=line.strip()[:120]))
    return out


# ---------------------------------------------------------------- compiler ground truth
def compile_check(root, include_dirs, variant, cflags, timeout=30):
    """Run qcc -fsyntax-only on every C file; return findings from real compiler errors."""
    qcc = shutil.which("qcc")
    if not qcc:
        return None, "qcc not found: source qnxsdp-env.sh first"
    out, n = [], 0
    incs = []
    for d in [root] + [os.path.join(root, x) for x in ("include", "src/include", "inc")]:
        if os.path.isdir(d):
            incs += ["-I" + d]
    incs += ["-I" + d for d in include_dirs]
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        for f in files:
            if not f.endswith(".c"):
                continue
            path = os.path.join(d, f)
            n += 1
            cmd = [qcc, "-V" + variant, "-fsyntax-only", "-D_QNX_SOURCE", "-w", "-I" + d] + incs + cflags + [path]
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            except subprocess.TimeoutExpired:
                continue
            errs = [l for l in r.stderr.splitlines() if re.search(r":\d+:\d+: (fatal )?error:", l)]
            for l in errs[:3]:
                m = re.match(r"(.*?):(\d+):\d+: (?:fatal )?error: (.*)", l)
                if m:
                    out.append(dict(rule="compile_error", sev="blocker", title="qcc reports a compile error on QNX",
                                    advice="Real compiler error from qcc for QNX; fix or shim the missing declaration.",
                                    file=os.path.relpath(m.group(1), root).replace("\\", "/"), line=int(m.group(2)),
                                    code=m.group(3)[:120]))
    return (out, n), None

# ---------------------------------------------------------------- scanning
def strip_comments(text):
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def scan_file(path, root, hdr_index=None):
    try:
        raw = open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return [], False
    rel = os.path.relpath(path, root).replace("\\", "/")
    lines = strip_comments(raw).splitlines()
    mask = active_mask(lines)
    findings = []
    skipped = 0
    for ln, line in enumerate(lines, 1):
        if not mask[ln - 1]:
            if any(r["rx"].search(line) for r in RULES):
                skipped += 1
            continue
        for r in RULES:
            if r["rx"].search(line):
                findings.append(dict(rule=r["id"], sev=r["sev"], title=r["title"], advice=r["advice"],
                                     file=rel, line=ln, code=line.strip()[:120]))
        if hdr_index:
            m = INC_RX.match(line)
            if m:
                h = m.group(1).strip()
                inc, local = hdr_index
                if "." in os.path.basename(h) and h not in inc and os.path.basename(h) not in local:
                    findings.append(dict(rule="missing_header", sev="blocker",
                                         title="header not found in the QNX SDK",
                                         advice="This header does not exist for QNX. Provide a shim (see --include-dir), "
                                                "guard the include with #ifndef __QNXNTO__, or use the POSIX equivalent.",
                                         file=rel, line=ln, code=line.strip()[:120]))
    text = "\n".join(l for l, a in zip(lines, mask) if a)
    if LINUX_GUARD.search(text) and not QNX_GUARD.search(text):
        for ln, (l, a) in enumerate(zip(lines, mask), 1):
            if a and LINUX_GUARD.search(l):
                findings.append(dict(rule="linux_guard", sev="warn", title="#ifdef __linux__ with no QNX branch",
                                     advice="Add an __QNX__/__QNXNTO__ branch or generalize to POSIX.",
                                     file=rel, line=ln, code=l.strip()[:120]))
                break
    return findings, True, skipped


def sysroot_check(sysroot, rule_id, cache_text):
    r = next((x for x in RULES if x["id"] == rule_id), None)
    if not r or not r["sym"]:
        return None
    pat = re.compile(r"\b" + re.escape(r["sym"]) + r"\b")
    return any(pat.search(t) for t in cache_text())


def make_header_text_loader(sysroot):
    d = os.path.join(sysroot, "usr", "include")
    base = d if os.path.isdir(d) else sysroot
    store = []

    def load():
        if not store:
            for dd, _, fs in os.walk(base):
                for f in fs:
                    if f.endswith(".h"):
                        try:
                            store.append(open(os.path.join(dd, f), encoding="utf-8", errors="ignore").read())
                        except OSError:
                            pass
        return store
    return load


KERNEL_RX = re.compile(r'#\s*include\s*<linux/(?:module|init|miscdevice|smp_lock|uaccess|spinlock)\.h>|MODULE_LICENSE\s*\(')


def is_kernel_code(path):
    """Linux kernel modules run inside the Linux kernel; they are not user-space code to port."""
    try:
        return bool(KERNEL_RX.search(open(path, encoding="utf-8", errors="replace").read()))
    except OSError:
        return False


def scan(root, sysroot=None, include_dirs=None, undefined=None, compile_variant=None, cflags=None):
    USER_UNDEFINED.update(undefined or [])
    findings, nfiles, builds, skipped, kernel = [], 0, [], 0, []
    hdr = build_header_index(root, sysroot, include_dirs) if sysroot else None
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        for f in files:
            if f in BUILD_FILES:
                builds.append((os.path.relpath(os.path.join(d, f), root).replace("\\", "/"), BUILD_FILES[f]))
            if os.path.splitext(f)[1].lower() in SRC_EXT:
                if is_kernel_code(os.path.join(d, f)):
                    kernel.append(os.path.relpath(os.path.join(d, f), root).replace("\\", "/"))
                    continue
                res = scan_file(os.path.join(d, f), root, hdr)
                if len(res) == 3:
                    fs_, ok, sk = res
                    skipped += sk
                    nfiles += ok
                    findings += fs_
    compiled = None
    if sysroot:
        findings += scan_libs(root, sysroot)
    if compile_variant:
        res_, err_ = compile_check(root, include_dirs or [], compile_variant, cflags or [])
        if err_:
            print("compile-check skipped:", err_, file=sys.stderr)
        else:
            findings += res_[0]
            compiled = res_[1]
    missing = {(x["file"], x["line"]) for x in findings if x["rule"] == "missing_header"}
    findings = [x for x in findings if not (x["rule"] == "linux_hdr" and (x["file"], x["line"]) in missing)]
    if sysroot:
        loader, cache = make_header_text_loader(sysroot), {}
        for x in findings:
            if x["rule"] == "missing_header":
                continue
            if x["rule"] not in cache:
                cache[x["rule"]] = sysroot_check(sysroot, x["rule"], loader)
            x["in_qnx_headers"] = cache[x["rule"]]
            if cache[x["rule"]] is True:
                x["sev"] = "info"
                x["advice"] = "Symbol found in the QNX SDP headers; likely supported. Verify behaviour. (" + x["advice"] + ")"
    score, verdict = readiness(findings)
    return dict(root=os.path.abspath(root), files_scanned=nfiles, findings=findings, build_systems=builds,
                score=score, verdict=verdict, compiled_files=compiled, sysroot=bool(sysroot), skipped_inactive=skipped, kernel_files=kernel)


def report(res):
    out = []
    c = Counter(x["sev"] for x in res["findings"])
    out.append(f"QNX portability report  ({res['files_scanned']} source files)")
    out.append(f"Port readiness: {res['score']}/100 ({res['verdict']})   blockers={c['blocker']} warnings={c['warn']} info={c['info']}")
    if res["sysroot"]:
        out.append("(symbols and headers verified against the QNX SDP)")
    if res.get("compiled_files") is not None:
        out.append(f"(ground truth: {res['compiled_files']} C files compiled with qcc -fsyntax-only)")
    if res.get("kernel_files"):
        out.append(f"({len(res['kernel_files'])} Linux kernel-module files skipped, not user-space code: {', '.join(res['kernel_files'])})")
    if res.get("skipped_inactive"):
        out.append(f"({res['skipped_inactive']} hits ignored: inside #if blocks that are not compiled on QNX)")
    by = defaultdict(list)
    for x in res["findings"]:
        by[x["rule"]].append(x)
    for sev in ("blocker", "warn", "info"):
        for rid, xs in sorted(by.items(), key=lambda kv: -len(kv[1])):
            if xs[0]["sev"] != sev:
                continue
            out.append(f"\n[{sev.upper()}] {xs[0]['title']}  x{len(xs)}")
            out.append(f"  fix: {xs[0]['advice']}")
            for x in xs[:5]:
                out.append(f"  {x['file']}:{x['line']}  {x['code']}")
            if len(xs) > 5:
                out.append(f"  ... and {len(xs) - 5} more")
    if res["build_systems"]:
        out.append("\nBuild system hints:")
        for f, h in res["build_systems"]:
            out.append(f"  {f}: {h}")
    return "\n".join(out)


def html_report(res):
    import html
    c = Counter(x["sev"] for x in res["findings"])
    by = defaultdict(list)
    for x in res["findings"]:
        by[x["rule"]].append(x)
    color = {"blocker": "#c0392b", "warn": "#d68910", "info": "#2471a3"}
    rows = []
    for sev in ("blocker", "warn", "info"):
        for rid, xs in sorted(by.items(), key=lambda kv: -len(kv[1])):
            if xs[0]["sev"] != sev:
                continue
            ex = "".join(f"<li><code>{html.escape(x['file'])}:{x['line']}</code> {html.escape(x['code'])}</li>" for x in xs[:6])
            more = f"<li>... and {len(xs) - 6} more</li>" if len(xs) > 6 else ""
            rows.append(f"<details><summary><b style='color:{color[sev]}'>{sev.upper()}</b> {html.escape(xs[0]['title'])} "
                        f"<span class=n>x{len(xs)}</span></summary><p>{html.escape(xs[0]['advice'])}</p><ul>{ex}{more}</ul></details>")
    vc = {"ready": "#1e8449", "needs-work": "#d68910", "blocked": "#c0392b"}[res["verdict"]]
    return f"""<!doctype html><meta charset=utf-8><title>QNX portability report</title>
<style>body{{font:15px/1.5 system-ui;max-width:880px;margin:2rem auto;padding:0 1rem;color:#222}}
.score{{font-size:64px;font-weight:700;color:{vc}}} .n{{color:#888}} details{{border-bottom:1px solid #ddd;padding:.5rem 0}}
code{{background:#f4f4f4;padding:0 .25rem}} .pill{{display:inline-block;padding:.1rem .6rem;border-radius:1rem;color:#fff;background:{vc}}}</style>
<h1>QNX portability report</h1><p>{html.escape(res['root'])}</p>
<div><span class=score>{res['score']}</span>/100 <span class=pill>{res['verdict']}</span></div>
<p>{res['files_scanned']} source files &middot; <b>{c['blocker']}</b> blockers &middot; <b>{c['warn']}</b> warnings &middot; <b>{c['info']}</b> info
{'&middot; verified against the QNX SDP headers' if res['sysroot'] else ''} &middot; {res.get('skipped_inactive', 0)} hits ignored (not compiled on QNX)</p>
{''.join(rows)}"""


def gen_shims(dest, findings):
    """Copy the bundled porting-layer headers that fix the missing headers found in this scan."""
    import shutil
    src = os.path.join(os.path.dirname(__file__), "shims")
    missing = {re.search(r"<([^>]+)>", x["code"]).group(1) for x in findings
               if x["rule"] == "missing_header" and re.search(r"<([^>]+)>", x["code"])}
    wanted = {"qnx-compat.h"}
    if "sys/syscall.h" in missing:
        wanted.add("sys/syscall.h")
    if "numa.h" in missing:
        wanted.add("numa.h")
    done = []
    for rel in sorted(wanted):
        out = os.path.join(dest, rel)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        shutil.copy(os.path.join(src, rel), out)
        done.append(rel)
    return done, sorted(missing - {"sys/syscall.h", "numa.h"})


def main(argv=None):
    ap = argparse.ArgumentParser(prog="portcheck", description="Scan a C/C++ project for Linux-only code that blocks a QNX 8.0 port.")
    ap.add_argument("path")
    ap.add_argument("--sysroot", help="QNX target sysroot ($QNX_TARGET) to verify symbols and #include <...> against the real SDK")
    ap.add_argument("--include-dir", action="append", default=[], help="extra header dir (e.g. a porting-layer compat/ dir); repeatable")
    ap.add_argument("--assume-undefined", action="append", default=[], metavar="MACRO", help="treat this feature macro (e.g. HAVE_LIBCPUPOWER) as not defined in your QNX build; repeatable")
    ap.add_argument("--compile-check", nargs="?", const="gcc_ntox86_64", metavar="VARIANT", help="also run qcc -fsyntax-only on every .c file (default variant gcc_ntox86_64) and report real compiler errors")
    ap.add_argument("--cflags", default="", help="extra flags for --compile-check; use the = form: --cflags=\"-include compat/qnx-compat.h -DVERSION=1\"")
    ap.add_argument("--html", help="write a self-contained HTML report to this file")
    ap.add_argument("--gen-shims", metavar="DIR", help="write ready-made porting-layer headers for the missing headers found into DIR")
    ap.add_argument("--json", help="write JSON report to this file")
    a = ap.parse_args(argv)
    res = scan(a.path, a.sysroot, a.include_dir, a.assume_undefined, a.compile_check, shlex.split(a.cflags))
    sys.stdout.reconfigure(encoding="utf-8")
    print(report(res))
    if a.html:
        open(a.html, "w", encoding="utf-8").write(html_report(res))
        print(f"\nHTML report: {a.html}")
    if a.gen_shims:
        done, left = gen_shims(a.gen_shims, res["findings"])
        print(f"\nPorting layer written to {a.gen_shims}: {', '.join(done)}")
        print(f"  build with:  qcc ... -include {a.gen_shims}/qnx-compat.h -I{a.gen_shims}")
        if left:
            print("  still missing (no ready-made shim): " + ", ".join(left))
    if a.json:
        json.dump(res, open(a.json, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    return 0
