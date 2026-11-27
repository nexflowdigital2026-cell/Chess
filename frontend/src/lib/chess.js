import { Chess, SQUARES } from "chess.js";

// Οι προορισμοί κάθε κομματιού για το chessground
export function dests(chess) {
  const map = new Map();
  for (const s of SQUARES) {
    const ms = chess.moves({ square: s, verbose: true });
    if (ms.length) map.set(s, ms.map((m) => m.to));
  }
  return map;
}

export function turnColor(chess) {
  return chess.turn() === "w" ? "white" : "black";
}

// EPD όπως το python-chess: en passant μόνο αν υπάρχει νόμιμο αρπάγμα
export function epd(fen) {
  const parts = fen.split(" ");
  if (parts[3] && parts[3] !== "-") {
    try {
      const c = new Chess(fen);
      const legal = c.moves({ verbose: true }).some((m) => m.flags.includes("e"));
      if (!legal) parts[3] = "-";
    } catch { /* ignore */ }
  }
  return parts.slice(0, 4).join(" ");
}

export function fullFen(e) {
  return e.split(" ").length === 4 ? `${e} 0 1` : e;
}

export function uciToMove(uci) {
  return { from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci.length > 4 ? uci[4] : undefined };
}

export function moveToUci(m) {
  return m.from + m.to + (m.promotion || "");
}

// Δοκιμάζει μια κίνηση. Επιστρέφει το αντικείμενο κίνησης του chess.js ή null.
export function tryMove(chess, move) {
  try {
    return chess.move(move);
  } catch {
    return null;
  }
}

export function safeChess(fen) {
  try {
    return new Chess(fen);
  } catch {
    return null;
  }
}

// Win% (POV λευκών) από cp ή ματ, ίδιος τύπος με το backend
export function winPct(cp, mate) {
  if (mate !== null && mate !== undefined) return mate > 0 ? 100 : 0;
  if (cp === null || cp === undefined) return 50;
  if (Math.abs(cp) >= 10000) return cp > 0 ? 100 : 0;
  const c = Math.max(-1000, Math.min(1000, cp));
  return 50 + 50 * (2 / (1 + Math.exp(-0.00368208 * c)) - 1);
}

export function evalText(cp, mate) {
  if (mate !== null && mate !== undefined) return `M${mate}`;
  if (cp === null || cp === undefined) return "";
  if (Math.abs(cp) >= 10000) return "#";
  return (cp > 0 ? "+" : "") + (cp / 100).toFixed(1);
}

// Αντιστρέφει τη σειρά κίνησης (για το Blunder Shield: «τι απειλεί ο αντίπαλος;»)
export function flipTurn(fen) {
  const p = fen.split(" ");
  p[1] = p[1] === "w" ? "b" : "w";
  p[3] = "-";
  return p.join(" ");
}

export const GRADE_META = {
  brilliant: { sym: "!!", color: "#1baca6" },
  great: { sym: "!", color: "#5c8bb0" },
  best: { sym: "★", color: "#81b64c" },
  excellent: { sym: "✓", color: "#96bc4b" },
  good: { sym: "✓", color: "#95b776" },
  book: { sym: "≡", color: "#a88865" },
  inaccuracy: { sym: "?!", color: "#f0c15c" },
  mistake: { sym: "?", color: "#e6912c" },
  blunder: { sym: "??", color: "#ca3431" },
};

export function gradeBadgeSvg(grade) {
  const m = GRADE_META[grade];
  if (!m) return null;
  const size = m.sym.length > 1 ? 30 : 38;
  return `<g transform="translate(70 2)"><circle cx="14" cy="14" r="16" fill="${m.color}" stroke="#fff" stroke-width="3"/><text x="14" y="15" font-size="${size}" font-weight="700" fill="#fff" text-anchor="middle" dominant-baseline="central" font-family="sans-serif">${m.sym}</text></g>`;
}

export function pickWeighted(items, weightFn) {
  const total = items.reduce((s, x) => s + Math.max(0.0001, weightFn(x)), 0);
  let r = Math.random() * total;
  for (const x of items) {
    r -= Math.max(0.0001, weightFn(x));
    if (r <= 0) return x;
  }
  return items[items.length - 1];
}
