import { cn } from "../../lib/cn";

/** A case folder with three marks in a row: the hand-off from one agent to the next. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" fill="none" aria-hidden="true" className={cn("size-7", className)}>
      <path
        d="M2.5 8A2.5 2.5 0 0 1 5 5.5h7.2l2.6 3H27A2.5 2.5 0 0 1 29.5 11v13.5A2.5 2.5 0 0 1 27 27H5a2.5 2.5 0 0 1-2.5-2.5Z"
        strokeWidth="1.4"
        className="fill-accent-solid stroke-accent-line"
      />
      <path d="M9 18.5h14" stroke="#1c1e1a" strokeWidth="1.8" />
      <circle cx="9" cy="18.5" r="2.7" fill="#1c1e1a" />
      <circle cx="16" cy="18.5" r="2.7" fill="#1c1e1a" />
      <circle cx="23" cy="18.5" r="2.7" fill="#1c1e1a" />
    </svg>
  );
}
