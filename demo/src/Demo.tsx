import React from "react";
import {AbsoluteFill, Sequence, useCurrentFrame, interpolate, Audio, staticFile} from "remotion";
import narration from "../narration.json";
import durations from "./durations.json";
import {Terminal, Line} from "./Terminal";

const S = 30;
const sec = (n: number) => Math.round(n * S);

const before: Line[] = [
  {t: "QNX portability report  (34 source files)"},
  {t: "Port readiness: 44/100 (blocked)   blockers=42 warnings=15 info=75"},
  {t: "(symbols and headers verified against the QNX SDP)"},
  {t: "(2 Linux kernel-module files skipped, not user-space code)"},
  {t: ""},
  {t: "[BLOCKER] header not found in the QNX SDK  x36"},
  {t: "  sched_deadline/deadline_test.c:33  #include <sys/syscall.h>"},
  {t: "  sched_deadline/deadline_test.c:39  #include <sys/vfs.h>"},
  {t: "[BLOCKER] raw Linux syscall()  x4"},
  {t: "  lib/rt-utils.c:293  return syscall(SYS_gettid);"},
  {t: "[BLOCKER] linked library not found in the QNX SDK  x2"},
  {t: "[WARN] /proc filesystem access  x8"},
  {t: "[WARN] /sys filesystem access  x7"},
  {t: "[INFO] CPU affinity  x73"},
  {t: "  fix: Symbol found in the QNX SDP headers; likely supported. Verify behaviour."},
  {t: "[INFO] prctl()  x2"},
];
const after: Line[] = [
  {t: "QNX portability report  (2 source files)"},
  {t: "Port readiness: 98/100 (ready)   blockers=0 warnings=1 info=3"},
  {t: "(symbols and headers verified against the QNX SDP)"},
  {t: "(ground truth: 1 C files compiled with qcc -fsyntax-only)"},
  {t: "(5 hits ignored: inside #if blocks that are not compiled on QNX)"},
  {t: ""},
  {t: "[WARN] /proc filesystem access  x1"},
  {t: '  cyclictest.c:2304  fd = open("/proc/loadavg", O_RDONLY, 0666);'},
  {t: ""},
  {t: "[INFO] CPU affinity  x3"},
  {t: "  fix: Symbol found in the QNX SDP headers; likely supported. Verify behaviour."},
];
const run: Line[] = [
  {t: "QNX noname 8.0.0 2026/10/30-09:10:05EDT x86pc x86_64"},
  {t: "# cyclictest --default-system -t1 -p80 -i1000 -l2000 -q"},
  {t: "WARN: not setting cpu_dma_latency from cyclictest"},
  {t: "WARN: High resolution timers not available"},
  {t: "T: 0 (    2) P:80 I:1000 C:   2000 Min:    506 Act:  568 Avg:  571 Max:    1025", c: "#7ee787"},
  {t: ""},
  {t: "Emulated machine (QEMU): these latencies are NOT QNX performance.", c: "#ffd166"},
];

const Caption: React.FC<{text: string}> = ({text}) => (
  <div style={{position: "absolute", top: 40, left: 80, right: 80, textAlign: "center", fontFamily: "sans-serif", fontSize: 44, fontWeight: 600, color: "#f0f6fc"}}>{text}</div>
);
const Fade: React.FC<{children: React.ReactNode; dur: number}> = ({children, dur}) => {
  const f = useCurrentFrame();
  const o = interpolate(f, [0, 10, dur - 10, dur], [0, 1, 1, 0], {extrapolateLeft: "clamp", extrapolateRight: "clamp"});
  return <AbsoluteFill style={{opacity: o}}>{children}</AbsoluteFill>;
};
const Bg: React.FC<{children: React.ReactNode}> = ({children}) => (
  <AbsoluteFill style={{background: "linear-gradient(160deg,#0b1020,#111a33)", justifyContent: "center"}}>{children}</AbsoluteFill>
);
const Big: React.FC<{lines: string[]; sub?: string[]}> = ({lines, sub}) => (
  <Bg>
    <div style={{textAlign: "center", fontFamily: "sans-serif", color: "#f0f6fc", padding: "0 120px"}}>
      {lines.map((l, i) => <div key={i} style={{fontSize: i === 0 ? 96 : 56, fontWeight: i === 0 ? 800 : 500, marginBottom: 24}}>{l}</div>)}
      {sub?.map((l, i) => <div key={i} style={{fontSize: 38, color: "#9ca3af", marginTop: 12}}>{l}</div>)}
    </div>
  </Bg>
);
const Port: React.FC = () => {
  const rows = [
    ["sys/syscall.h missing", "empty shim"],
    ["numa.h / libnuma", "libnuma shim (numa_available() = -1)"],
    ["cpu_set_t, sched_setaffinity", "built on ThreadCtl(_NTO_TCTL_RUNMASK)"],
    ["SCHED_BATCH / IDLE / DEADLINE", "defined to unused values"],
    ["duplicate gettid()", "use QNX's own"],
    ["SIGEV_THREAD_ID", "SIGEV_SIGNAL_THREAD"],
    ["RLIMIT_RTPRIO", "skip check (not on QNX)"],
  ];
  const f = useCurrentFrame();
  return (
    <Bg>
      <Caption text="The port: an 80-line patch + a header-only porting layer. Upstream is not forked." />
      <div style={{width: 1500, margin: "60px auto 0", fontFamily: "sans-serif", fontSize: 38, color: "#e6edf3"}}>
        {rows.map((r, i) => (
          <div key={i} style={{display: "flex", padding: "14px 0", borderBottom: "1px solid #30363d", opacity: f > i * 28 ? 1 : 0}}>
            <div style={{flex: 1, color: "#ff8787"}}>{r[0]}</div><div style={{width: 60}}>→</div><div style={{flex: 1.1, color: "#8ce99a"}}>{r[1]}</div>
          </div>
        ))}
      </div>
    </Bg>
  );
};

const parts: [number, React.ReactNode][] = [
  [0, <Big lines={["qnx-portkit"]} sub={["Check a Linux C project against your real QNX SDP 8.0, then port it.", "QNX Global Hackathon · Developer Tooling"]} />],
  [0, <Big lines={["Will it port to QNX?"]} sub={["API tables go stale: QNX 8.0 already declares epoll, eventfd, timerfd, signalfd, getrandom.", "portcheck asks your installed SDK, and can ask qcc itself."]} />],
  [0, <Bg><Caption text="Scan upstream rt-tests v2.11 against the QNX SDP 8.0 (output abridged)" /><div style={{marginTop: 40}}><Terminal title="portcheck: before" cmd='python3 -m portcheck rt-tests/src --sysroot "$QNX_TARGET"' lines={before} perLine={26} size={26} /></div></Bg>],
  [0, <Port />],
  [0, <Bg><Caption text="Same scan on the ported cyclictest, with qcc as ground truth" /><div style={{marginTop: 40}}><Terminal title="portcheck: after" cmd="python3 -m portcheck rt-tests/src/cyclictest --sysroot $QNX_TARGET --compile-check --cflags=-DVERSION=2.11 ..." lines={after} perLine={26} size={26} /></div></Bg>],
  [0, <Bg><Caption text="Ported cyclictest (built with qcc) running on QNX 8.0, x86_64 in QEMU. Real console output." /><div style={{marginTop: 40}}><Terminal title="QNX 8.0 serial console" cmd="uname -a" lines={run} perLine={60} size={27} highlight="T: 0" /></div></Bg>],
  [0, <Big lines={["github.com/17291856/qnx-portkit"]} sub={["portcheck: MIT · cyclictest port: GPL-2.0-or-later", "Limits: verified on x86_64 QEMU only; portcheck checks existence, not behaviour."]} />],
];
const durs = durations.map((d: number) => Math.ceil((d + 1.3) * S));
export const TOTAL = durs.reduce((a: number, b: number) => a + b, 0);
const Sub: React.FC<{text: string; dur: number; audio: number}> = ({text, dur, audio}) => {
  const f = useCurrentFrame();
  const sents = text.match(/[^.:]+[.:]?/g)!.map((x) => x.trim()).filter(Boolean);
  const total = sents.reduce((a, x) => a + x.length, 0);
  const span = audio * S;
  let acc = 0, cur = sents[sents.length - 1];
  for (const x of sents) { acc += (x.length / total) * span; if (f < acc + 8) { cur = x; break; } }
  return (
    <div style={{position: "absolute", bottom: 36, left: 0, right: 0, display: "flex", justifyContent: "center"}}>
      <div style={{maxWidth: 1600, background: "#000b", color: "#fff", fontFamily: "sans-serif", fontSize: 34, padding: "10px 26px", borderRadius: 10, textAlign: "center", lineHeight: 1.3}}>{cur}</div>
    </div>
  );
};
export const Demo: React.FC = () => {
  let from = 0;
  return (
    <AbsoluteFill style={{background: "#0b1020"}}>
      {parts.map(([, el], i) => {
        const d = durs[i];
        const seq = (
          <Sequence key={i} from={from} durationInFrames={d}>
            <Fade dur={d}>{el}</Fade>
            <Audio src={staticFile(`narration/s${i}.wav`)} />
            <Sub text={narration[i]} dur={d} audio={durations[i]} />
          </Sequence>
        );
        from += d;
        return seq;
      })}
    </AbsoluteFill>
  );
};
