import React from "react";
import {useCurrentFrame} from "remotion";

export type Line = {t: string; c?: string};
const colorOf = (t: string, c?: string) => {
  if (c) return c;
  if (t.startsWith("[BLOCKER]")) return "#ff6b6b";
  if (t.startsWith("[WARN]")) return "#ffd166";
  if (t.startsWith("[INFO]")) return "#74c0fc";
  if (t.startsWith("Port readiness")) return "#ffffff";
  if (t.trim().startsWith("fix:")) return "#8b949e";
  return "#c9d1d9";
};

export const Terminal: React.FC<{title: string; cmd: string; lines: Line[]; perLine?: number; typeSpeed?: number; size?: number; highlight?: string}> = ({
  title, cmd, lines, perLine = 8, typeSpeed = 1.6, size = 30, highlight,
}) => {
  const f = useCurrentFrame();
  const typed = Math.min(cmd.length, Math.floor(f * typeSpeed));
  const startOut = Math.ceil(cmd.length / typeSpeed) + 20;
  const shown = Math.max(0, Math.min(lines.length, Math.floor((f - startOut) / perLine) + 1));
  return (
    <div style={{width: 1760, margin: "0 auto", background: "#0d1117", borderRadius: 14, border: "1px solid #30363d", overflow: "hidden", boxShadow: "0 20px 60px #0008"}}>
      <div style={{background: "#161b22", padding: "12px 20px", color: "#8b949e", fontFamily: "sans-serif", fontSize: 22, display: "flex", gap: 10, alignItems: "center"}}>
        <span style={{width: 14, height: 14, borderRadius: 7, background: "#ff5f56"}} /><span style={{width: 14, height: 14, borderRadius: 7, background: "#ffbd2e"}} /><span style={{width: 14, height: 14, borderRadius: 7, background: "#27c93f"}} />
        <span style={{marginLeft: 16}}>{title}</span>
      </div>
      <div style={{padding: "22px 30px", fontFamily: "Consolas, 'Courier New', monospace", fontSize: size, lineHeight: 1.38, color: "#c9d1d9", minHeight: 600, whiteSpace: "pre"}}>
        <div><span style={{color: "#7ee787"}}>$ </span>{cmd.slice(0, typed)}{typed < cmd.length || f % 30 < 15 ? "▌" : ""}</div>
        {lines.slice(0, shown).map((l, i) => (
          <div key={i} style={{color: colorOf(l.t, l.c), fontWeight: l.t.startsWith("Port readiness") || (highlight && l.t.includes(highlight)) ? 700 : 400, background: highlight && l.t.includes(highlight) ? "#1f6feb55" : undefined}}>{l.t || " "}</div>
        ))}
      </div>
    </div>
  );
};
