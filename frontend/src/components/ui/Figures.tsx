import type { ReactNode } from "react";

export interface Figure {
  label: string;
  value: ReactNode;
  /** What the value is made of, e.g. "212 of 240". */
  note?: ReactNode;
}

/** Figures side by side, ruled like the head of a table. */
export function Figures({ figures, label }: { figures: readonly Figure[]; label: string }) {
  return (
    <dl
      aria-label={label}
      className="grid grid-cols-2 gap-x-6 gap-y-5 border-y border-line py-4 sm:auto-cols-auto sm:grid-flow-col sm:grid-cols-none"
    >
      {figures.map(({ label: name, value, note }) => (
        <div key={name} className="flex flex-col">
          <dt className="text-sm text-fg-muted">{name}</dt>
          <dd className="mt-0.5 text-2xl leading-tight font-bold tracking-[-0.01em]">{value}</dd>
          {note && <dd className="mt-0.5 text-sm text-fg-subtle">{note}</dd>}
        </div>
      ))}
    </dl>
  );
}
