import { useId, type ReactNode } from "react";
import { cn } from "../../lib/cn";
import { inputClasses } from "./styles";

function CharCount({ id, length, max }: { id: string; length: number; max: number }) {
  return (
    <span
      id={id}
      className={cn(
        "text-xs tabular-nums",
        length > max ? "text-danger" : length > max * 0.9 ? "text-warning" : "text-fg-subtle",
      )}
    >
      {length} / {max}
      <span className="sr-only"> characters</span>
    </span>
  );
}

interface TextFieldProps {
  label: ReactNode;
  name?: string;
  value: string;
  onChange: (value: string) => void;
  /** Shown next to the label; the longest text that the server takes. */
  max?: number;
  optional?: boolean;
  hint?: ReactNode;
  /** What is wrong; null if nothing is, or if it is too early to say. */
  error?: string | null;
  placeholder?: string;
  /** With rows it is a text area. */
  rows?: number;
  required?: boolean;
  className?: string;
}

/** A labelled text input with its length, a hint and its error. */
export function TextField({
  label, name, value, onChange, max, optional = false, hint, error = null, placeholder, rows, required, className,
}: TextFieldProps) {
  const id = useId();
  const described = [max && `${id}-count`, hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(" ");
  const shared = {
    id,
    name,
    value,
    required,
    placeholder,
    "aria-invalid": error !== null || undefined,
    "aria-describedby": described || undefined,
    onChange: (event: { target: { value: string } }) => onChange(event.target.value),
  };
  return (
    <div className={className}>
      <div className="flex items-baseline justify-between gap-3">
        <label htmlFor={id} className="text-sm font-semibold">
          {label}
          {optional && <span className="font-normal text-fg-subtle"> (optional)</span>}
        </label>
        {max !== undefined && <CharCount id={`${id}-count`} length={value.length} max={max} />}
      </div>
      {hint && (
        <p id={`${id}-hint`} className="mt-0.5 text-sm leading-5 text-fg-muted">
          {hint}
        </p>
      )}
      {rows ? (
        <textarea {...shared} rows={rows} className={cn(inputClasses, "mt-1.5 resize-y")} />
      ) : (
        <input {...shared} type="text" className={cn(inputClasses, "mt-1.5")} />
      )}
      {error && (
        <p id={`${id}-error`} className="mt-1.5 text-sm text-danger">
          {error}
        </p>
      )}
    </div>
  );
}
