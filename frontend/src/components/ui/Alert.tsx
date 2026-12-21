import { CircleAlert, CircleCheck, Info, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "../../lib/cn";

type AlertTone = "info" | "success" | "warning" | "danger";

const STYLES: Record<AlertTone, { box: string; icon: string; Icon: typeof Info }> = {
  info: { box: "border-line-strong bg-surface", icon: "text-fg-muted", Icon: Info },
  success: { box: "border-success bg-success-soft", icon: "text-success", Icon: CircleCheck },
  warning: { box: "border-warning bg-warning-soft", icon: "text-warning", Icon: TriangleAlert },
  danger: { box: "border-danger bg-danger-soft", icon: "text-danger", Icon: CircleAlert },
};

interface AlertProps {
  tone?: AlertTone;
  title?: ReactNode;
  children?: ReactNode;
  actions?: ReactNode;
  className?: string;
  /** "alert" for errors that need attention now, "status" for polite updates. */
  role?: "alert" | "status";
}

/** A note clipped to the page: a ruled left edge in the tone's colour, then the message. */
export function Alert({ tone = "info", title, children, actions, className, role }: AlertProps) {
  const { box, icon, Icon } = STYLES[tone];
  return (
    <div role={role} className={cn("flex gap-3 rounded-[3px] border-l-4 px-4 py-3.5 text-sm", box, className)}>
      <Icon aria-hidden="true" className={cn("mt-0.5 size-5 shrink-0", icon)} />
      <div className="min-w-0 flex-1 leading-6">
        {title && <p className="font-semibold text-fg">{title}</p>}
        {children && <div className={cn("text-fg-muted", title ? "mt-0.5" : undefined)}>{children}</div>}
        {actions && <div className="mt-3 flex flex-wrap gap-2">{actions}</div>}
      </div>
    </div>
  );
}
