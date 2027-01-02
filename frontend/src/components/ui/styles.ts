import { cn } from "../../lib/cn";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";
export type ButtonSize = "sm" | "md" | "lg" | "icon";

const VARIANTS: Record<ButtonVariant, string> = {
  // Mustard with ink text, like the label on a case folder.
  primary:
    "border border-accent-line bg-accent-solid font-semibold text-accent-on hover:bg-accent-solid-hover disabled:hover:bg-accent-solid",
  secondary:
    "border border-line-strong bg-surface text-fg hover:border-fg-muted hover:bg-surface-muted disabled:hover:bg-surface",
  ghost: "text-fg-muted hover:bg-surface-muted hover:text-fg",
  danger:
    "border border-danger bg-surface text-danger hover:bg-danger-soft disabled:hover:bg-surface",
};

const SIZES: Record<ButtonSize, string> = {
  sm: "h-8 gap-1.5 rounded-[5px] px-3 text-sm",
  md: "h-10 gap-2 rounded-md px-4 text-sm",
  lg: "h-12 gap-2 rounded-md px-5 text-base",
  icon: "size-9 rounded-md",
};

/** Shared button look, also used for links styled as buttons. */
export function buttonClasses(variant: ButtonVariant = "primary", size: ButtonSize = "md", extra?: string) {
  return cn(
    "inline-flex shrink-0 items-center justify-center font-medium whitespace-nowrap transition-colors duration-150",
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
    "disabled:cursor-not-allowed disabled:opacity-60",
    VARIANTS[variant],
    SIZES[size],
    extra,
  );
}

/** Inline text link: ink with an ochre underline, highlighted on hover. */
export const textLinkClasses =
  "font-medium text-fg underline decoration-accent-solid decoration-2 underline-offset-[3px] hover:bg-accent-soft";

/** A sheet of paper on the desk: white, ruled at the edge, no shadow. */
export const sheetClasses = "rounded-[3px] border border-line bg-surface";

/** A checkbox with its text; the whole line can be pressed. */
export const checkboxLabelClasses = "flex w-fit cursor-pointer items-center gap-2 py-1.5 text-sm";
export const checkboxClasses = "size-4.5 shrink-0 accent-accent-line";

export const inputClasses = cn(
  "block w-full rounded-md border border-line-strong bg-surface px-3 py-2.5 text-base text-fg",
  "placeholder:text-fg-subtle",
  "focus:border-accent-line focus:outline-2 focus:outline-offset-0 focus:outline-ring",
  "disabled:cursor-not-allowed disabled:opacity-60",
  "aria-invalid:border-danger",
);
