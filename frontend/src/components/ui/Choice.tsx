import { useId } from "react";
import { cn } from "../../lib/cn";

interface OptionCardProps<T extends string> {
  name: string;
  value: T;
  checked: boolean;
  onSelect: (value: T) => void;
  title: string;
  description: string;
}

/** A radio choice drawn as an index card; the chosen one is marked with the highlighter. */
function OptionCard<T extends string>({ name, value, checked, onSelect, title, description }: OptionCardProps<T>) {
  return (
    <label
      className={cn(
        "relative flex cursor-pointer flex-col gap-1 rounded-md border py-3 pr-3 pl-9 text-sm transition-colors",
        "has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-ring",
        checked ? "border-accent-line bg-accent-soft" : "border-line-strong bg-surface hover:bg-surface-muted",
      )}
    >
      <span
        aria-hidden="true"
        className={cn(
          "absolute top-3.5 left-3 flex size-4 items-center justify-center rounded-full border-2",
          checked ? "border-accent-line" : "border-line-strong",
        )}
      >
        {checked && <span className="size-1.5 rounded-full bg-accent-line" />}
      </span>
      <input
        type="radio"
        name={name}
        value={value}
        checked={checked}
        onChange={() => onSelect(value)}
        className="sr-only"
      />
      <span className={cn("font-semibold", checked ? "text-accent-soft-fg" : "text-fg")}>{title}</span>
      <span className="text-sm leading-5 text-fg-muted">{description}</span>
    </label>
  );
}

interface ChoiceProps<T extends string> {
  legend: string;
  options: readonly { value: T; title: string; description: string }[];
  value: T;
  onChange: (value: T) => void;
}

/** One of a few options that each need a sentence of explanation. */
export function Choice<T extends string>({ legend, options, value, onChange }: ChoiceProps<T>) {
  const name = useId();
  return (
    <fieldset>
      <legend className="text-sm font-semibold">{legend}</legend>
      <div className="mt-2 grid gap-2 sm:grid-cols-3">
        {options.map((option) => (
          <OptionCard<T>
            key={option.value}
            {...option}
            name={name}
            checked={value === option.value}
            onSelect={onChange}
          />
        ))}
      </div>
    </fieldset>
  );
}
