import { useState } from "react";
import { GRADE_META } from "../lib/chess.js";

/** Γράφημα Win% (POV λευκών) ανά κίνηση. Κλικ σε σημείο = μετάβαση στην κίνηση. */
export default function EvalGraph({ moves, current, onSelect, height = 90 }) {
  const [hover, setHover] = useState(null);
  if (!moves || !moves.length) return null;
  const w = 600;
  const pts = [{ ply: 0, w: whiteWin(moves[0], true) }].concat(
    moves.map((m) => ({ ply: m.ply, w: whiteWin(m, false), m })),
  );
  const n = pts.length - 1 || 1;
  const x = (i) => (i / n) * w;
  const y = (v) => height - (v / 100) * height;
  const line = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.w).toFixed(1)}`).join("");
  const area = `${line}L${w},${height}L0,${height}Z`;
  const curIdx = pts.findIndex((p) => p.ply === current);
  const hv = hover !== null ? pts[hover] : null;

  const pick = (e) => {
    const r = e.currentTarget.getBoundingClientRect();
    const i = Math.round(((e.clientX - r.left) / r.width) * n);
    return Math.max(0, Math.min(n, i));
  };

  return (
    <div className="eval-graph">
      <svg viewBox={`0 0 ${w} ${height}`} preserveAspectRatio="none"
        onMouseMove={(e) => setHover(pick(e))} onMouseLeave={() => setHover(null)}
        onClick={(e) => onSelect && onSelect(pts[pick(e)].ply)} role="img" aria-label="Win% graph">
        <rect x="0" y="0" width={w} height={height} className="eg-bg" />
        <path d={area} className="eg-area" />
        <line x1="0" x2={w} y1={height / 2} y2={height / 2} className="eg-mid" />
        <path d={line} className="eg-line" fill="none" vectorEffect="non-scaling-stroke" />
        {pts.map((p, i) => {
          const g = p.m && GRADE_META[p.m.grade];
          if (!p.m || !["blunder", "mistake", "brilliant", "great"].includes(p.m.grade)) return null;
          return <circle key={i} cx={x(i)} cy={y(p.w)} r="4" fill={g.color} stroke="var(--surface)" strokeWidth="2" vectorEffect="non-scaling-stroke" />;
        })}
        {curIdx >= 0 && <line x1={x(curIdx)} x2={x(curIdx)} y1="0" y2={height} className="eg-cur" vectorEffect="non-scaling-stroke" />}
        {hover !== null && <line x1={x(hover)} x2={x(hover)} y1="0" y2={height} className="eg-hover" vectorEffect="non-scaling-stroke" />}
      </svg>
      {hv && hv.m && (
        <div className="eg-tip" style={{ left: `${Math.min(80, Math.max(5, (hover / n) * 100))}%` }}>
          {Math.ceil(hv.ply / 2)}{hv.ply % 2 ? "." : "…"} {hv.m.san} · {hv.w.toFixed(0)}%
        </div>
      )}
    </div>
  );
}

function whiteWin(m, before) {
  // Τα win_before/after είναι από την πλευρά του παίκτη που κινείται
  const v = before ? m.win_before : m.win_after;
  if (v === null || v === undefined) return 50;
  return m.color === "white" ? v : 100 - v;
}
