import {
  BookOpenText,
  ChartNoAxesColumn,
  ClipboardList,
  FolderClosed,
  House,
  Plus,
  Settings,
  UsersRound,
  type LucideIcon,
} from "lucide-react";
import { Link, NavLink } from "react-router";
import { useMeta } from "../../hooks/metaContext";
import { cn } from "../../lib/cn";
import { LIMIT_REACHED, runsLeft } from "../../lib/quota";
import { GitHubMark } from "../layout/GitHubMark";
import { LogoMark } from "../layout/LogoMark";
import { ThemeToggle } from "../layout/ThemeToggle";
import { buttonClasses } from "../ui/styles";
import { useWorkspace } from "./workspaceContext";

interface Place {
  to: string;
  label: string;
  Icon: LucideIcon;
}

const PLACES: Place[] = [
  { to: "/workspace", label: "Overview", Icon: House },
  { to: "/research", label: "Research", Icon: ClipboardList },
  { to: "/projects", label: "Projects", Icon: FolderClosed },
  { to: "/sources", label: "Sources", Icon: BookOpenText },
  { to: "/analytics", label: "Analytics", Icon: ChartNoAxesColumn },
];

const SETUP: Place[] = [
  { to: "/team", label: "Team", Icon: UsersRound },
  { to: "/settings", label: "Settings", Icon: Settings },
];

function PlaceLinks({ places }: { places: Place[] }) {
  return (
    <ul className="space-y-0.5">
      {places.map(({ to, label, Icon }) => (
        <li key={to}>
          <NavLink
            to={to}
            className={({ isActive }) =>
              cn(
                "flex items-center gap-3 rounded-[3px] border-l-[3px] px-3 py-2 text-sm font-medium transition-colors",
                isActive
                  ? "border-accent-solid bg-accent-soft text-accent-soft-fg"
                  : "border-transparent text-fg-muted hover:bg-surface-muted hover:text-fg",
              )
            }
          >
            <Icon aria-hidden="true" className="size-4.5 shrink-0" />
            {label}
          </NavLink>
        </li>
      ))}
    </ul>
  );
}

/** How many runs the visitor can still start, and which limit says so. */
function QuotaLine() {
  const { usage } = useWorkspace().usage;
  if (!usage) return null;
  const { count, limit } = runsLeft(usage);
  const windows = {
    hour: `of ${usage.jobs_per_ip_per_hour} an hour`,
    day: `of ${usage.jobs_per_ip_per_day} a day`,
    instance: `of ${usage.global_jobs_per_day} a day for all visitors`,
  };
  return (
    <p data-testid="runs-left" className="px-3 text-sm leading-5 text-fg-muted">
      <span className={cn("font-semibold tabular-nums", count === 0 ? "text-warning" : "text-fg")}>
        {count} {count === 1 ? "run" : "runs"} left
      </span>{" "}
      {count === 0 ? <span className="mt-1 block">{LIMIT_REACHED[limit]}</span> : windows[limit]}
    </p>
  );
}

/** The side of the workspace: where to go, and what is left to start. */
export function Navigation() {
  const { meta } = useMeta();
  return (
    <div className="flex min-h-full flex-col gap-6 px-3 py-4">
      <Link to="/" className="flex items-center gap-2.5 rounded-[3px] px-2 py-1 text-[0.9375rem] font-bold">
        <LogoMark />
        Research Team
      </Link>
      <Link to="/research/new" className={buttonClasses("primary", "md", "mx-1")}>
        <Plus aria-hidden="true" className="size-4" />
        New research
      </Link>
      <nav aria-label="Workspace" className="space-y-5">
        <PlaceLinks places={PLACES} />
        <PlaceLinks places={SETUP} />
      </nav>
      <div className="mt-auto space-y-3">
        <QuotaLine />
        <div className="flex items-center gap-1 border-t border-line pt-3">
          <Link to="/about" className="mr-auto rounded-[3px] px-3 py-2 text-sm text-fg-muted hover:text-fg">
            About &amp; docs
          </Link>
          {meta && (
            <a
              href={meta.repository_url}
              target="_blank"
              rel="noopener noreferrer"
              aria-label="Source code on GitHub (opens in a new tab)"
              title="Source code on GitHub"
              className={buttonClasses("ghost", "icon")}
            >
              <GitHubMark className="size-4.5" />
            </a>
          )}
          <ThemeToggle />
        </div>
      </div>
    </div>
  );
}
