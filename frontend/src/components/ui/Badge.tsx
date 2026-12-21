import type { ReactNode } from "react";
import { cn } from "../../lib/cn";

export type Tone = "neutral" | "accent" | "success" | "warning" | "danger";

const TONES: Record<Tone, string> = {
  neutral: "border-line-strong text-fg-muted",
  accent: "border-accent-line bg-accent-soft text-accent-soft-fg",
  success: "border-success-line bg-success-soft text-success",
  warning: "border-warning-line bg-warning-soft text-warning",
  danger: "border-danger-line bg-danger-soft text-danger",
};

interface BadgeProps {
  tone?: Tone;
  size?: "sm" | "md";
  children: ReactNode;
  className?: string;
}

export function Badge({ tone = "neutral", size = "sm", children, className }: BadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex max-w-full items-center gap-1.5 rounded-[3px] border font-semibold",
        size === "sm" ? "px-1.5 py-px text-xs" : "px-2 py-0.5 text-sm",
        TONES[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}
