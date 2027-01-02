import { cn } from "../../lib/cn";

export interface FilterOption<T extends string> {
  value: T;
  label: string;
  count?: number;
}

interface FilterButtonsProps<T extends string> {
  label: string;
  options: FilterOption<T>[];
  value: T;
  onChange: (value: T) => void;
}

/** A row of choices of which one is active. */
export function FilterButtons<T extends string>({ label, options, value, onChange }: FilterButtonsProps<T>) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-2">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={value === option.value}
          onClick={() => onChange(option.value)}
          className={cn(
            "rounded-[5px] border px-3 py-1.5 text-sm font-semibold transition-colors",
            value === option.value
              ? "border-accent-line bg-accent-soft text-accent-soft-fg"
              : "border-line-strong bg-surface text-fg-muted hover:bg-surface-muted hover:text-fg",
          )}
        >
          {option.label}
          {option.count !== undefined && <span className="font-medium tabular-nums"> {option.count}</span>}
        </button>
      ))}
    </div>
  );
}
