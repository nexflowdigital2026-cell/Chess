/** Μικρό γράφημα γραμμής (π.χ. ιστορικό rating). Μία σειρά, χωρίς υπόμνημα. */
export default function Sparkline({ values, width = 120, height = 28 }) {
  if (!values || values.length < 2) return null;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const d = values.map((v, i) => `${i ? "L" : "M"}${((i / (values.length - 1)) * width).toFixed(1)},${(height - 2 - ((v - min) / span) * (height - 4)).toFixed(1)}`).join("");
  return (
    <svg width={width} height={height} className="sparkline" role="img" aria-label={`${Math.round(values[0])} → ${Math.round(values[values.length - 1])}`}>
      <title>{`${Math.round(min)}–${Math.round(max)}`}</title>
      <path d={d} fill="none" stroke="var(--series-1)" strokeWidth="2" />
    </svg>
  );
}
