import { Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { cn } from "../../lib/cn";

interface SearchFieldProps {
  label: string;
  value: string;
  /** Called a moment after the visitor stops typing. */
  onChange: (value: string) => void;
  className?: string;
}

const SETTLE_MS = 250;

export function SearchField({ label, value, onChange, className }: SearchFieldProps) {
  const [text, setText] = useState(value);
  const [known, setKnown] = useState(value);
  const timer = useRef<number | undefined>(undefined);
  // The value can change from outside, e.g. when all filters are removed.
  if (known !== value) {
    setKnown(value);
    setText(value);
  }
  useEffect(() => () => window.clearTimeout(timer.current), []);

  return (
    <label className={cn("relative block", className)}>
      <span className="sr-only">{label}</span>
      <Search aria-hidden="true" className="pointer-events-none absolute top-3 left-3 size-4 text-fg-subtle" />
      <input
        type="search"
        placeholder={label}
        value={text}
        maxLength={200}
        onChange={(event) => {
          const next = event.target.value;
          setText(next);
          window.clearTimeout(timer.current);
          timer.current = window.setTimeout(() => {
            setKnown(next.trim());
            onChange(next.trim());
          }, SETTLE_MS);
        }}
        className="h-10 w-full rounded-md border border-line-strong bg-surface pr-3 pl-9 text-sm text-fg placeholder:text-fg-subtle focus:border-accent-line focus:outline-2 focus:outline-offset-0 focus:outline-ring"
      />
    </label>
  );
}
