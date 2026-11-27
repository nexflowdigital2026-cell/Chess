import { useEffect, useRef } from "react";
import { Chessground } from "chessground";
import "chessground/assets/chessground.base.css";
import "chessground/assets/chessground.brown.css";
import "chessground/assets/chessground.cburnett.css";
import { dests, safeChess, turnColor } from "../lib/chess.js";

/**
 * Σκακιέρα chessground.
 * - fen: θέση
 * - orientation: white / black
 * - movable: true για να κινεί ο χρήστης το χρώμα που παίζει (ή "both")
 * - onMove(from, to): καλείται μετά από κίνηση του χρήστη
 * - lastMove: [from, to]
 * - shapes: βέλη/κύκλοι (autoShapes)
 * - viewOnly: χωρίς αλληλεπίδραση
 * - onSquare(key): κλικ σε τετράγωνο (για brain games)
 */
export default function Board({
  fen, orientation = "white", movable = false, movableColor, onMove, lastMove, shapes = [],
  viewOnly = false, onSquare, coordinates = true, highlight,
}) {
  const el = useRef(null);
  const cg = useRef(null);
  const cbs = useRef({ onMove, onSquare });
  cbs.current = { onMove, onSquare };

  useEffect(() => {
    cg.current = Chessground(el.current, {
      animation: { enabled: true, duration: 180 },
      highlight: { lastMove: true, check: true },
      premovable: { enabled: false },
      draggable: { showGhost: true },
      drawable: { enabled: true, visible: true },
      events: {
        move: (orig, dest) => cbs.current.onMove && cbs.current.onMove(orig, dest),
        select: (key) => cbs.current.onSquare && cbs.current.onSquare(key),
      },
    });
    return () => cg.current && cg.current.destroy();
  }, []);

  useEffect(() => {
    if (!cg.current) return;
    const chess = fen ? safeChess(fen) : null;
    const color = chess ? turnColor(chess) : "white";
    const canMove = movable && chess && !viewOnly;
    const mc = movableColor || (movable === "both" ? "both" : color);
    cg.current.set({
      fen: fen ? fen.split(" ")[0] : "8/8/8/8/8/8/8/8",
      orientation,
      turnColor: color,
      check: chess ? chess.inCheck() : false,
      lastMove: lastMove || undefined,
      viewOnly: !!viewOnly,
      coordinates,
      movable: {
        free: false,
        color: canMove ? mc : undefined,
        dests: canMove ? dests(chess) : new Map(),
        showDests: true,
      },
      highlight: { lastMove: true, check: true, custom: highlight || new Map() },
    });
  }, [fen, orientation, movable, movableColor, lastMove && lastMove.join(), viewOnly, coordinates, highlight]);

  useEffect(() => {
    if (cg.current) cg.current.setAutoShapes(shapes || []);
  }, [JSON.stringify(shapes)]);

  return <div className="board-wrap"><div ref={el} className="cg-board-container" /></div>;
}
