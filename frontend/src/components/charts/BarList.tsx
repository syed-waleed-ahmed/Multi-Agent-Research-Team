import { formatNumber } from "../../lib/format";

interface BarListProps {
  label: string;
  bars: readonly { label: string; value: number }[];
}

/** Amounts of the same kind under each other, each with its number. */
export function BarList({ label, bars }: BarListProps) {
  const most = Math.max(1, ...bars.map((bar) => bar.value));
  return (
    <ul aria-label={label} className="space-y-3">
      {bars.map((bar) => (
        <li key={bar.label} className="text-sm">
          <div className="flex items-baseline justify-between gap-4">
            <span className="min-w-0 wrap-break-word">{bar.label}</span>
            <span className="font-semibold tabular-nums">{formatNumber(bar.value)}</span>
          </div>
          <span
            aria-hidden="true"
            className="mt-1 block h-2 rounded-r-sm bg-chart-done"
            style={{ width: `${(bar.value / most) * 100}%` }}
          />
        </li>
      ))}
    </ul>
  );
}
