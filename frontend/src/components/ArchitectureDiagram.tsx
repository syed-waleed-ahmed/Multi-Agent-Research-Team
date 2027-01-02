import { ArrowDown, ArrowRight, Cpu, Database, FileText, Globe, Monitor, Search, Server, Workflow } from "lucide-react";
import { Fragment, type ReactNode } from "react";
import { cn } from "../lib/cn";
import { TEAM } from "../lib/team";

function Box({ icon, title, text, className }: { icon: ReactNode; title: string; text: string; className?: string }) {
  return (
    <div className={cn("rounded-[3px] border border-line bg-surface p-4", className)}>
      <p className="flex items-center gap-2 font-bold text-fg">
        {icon}
        {title}
      </p>
      <p className="mt-1 text-sm leading-6 text-fg-muted">{text}</p>
    </div>
  );
}

function Connector({ label }: { label: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-2 text-sm text-fg-subtle" aria-hidden="true">
      <ArrowDown className="size-4" />
      {label}
    </div>
  );
}

const iconClass = "size-4 text-fg-muted";

/**
 * Request flow of the platform, drawn with HTML so it stays readable, themable
 * and accessible (the figure caption and box text carry the full description).
 */
export function ArchitectureDiagram() {
  return (
    <figure className="rounded-[3px] border border-line bg-page p-4 sm:p-6">
      <div className="mx-auto max-w-3xl">
        <Box
          icon={<Monitor aria-hidden="true" className={iconClass} />}
          title="Browser (React)"
          text="Holds the key of the workspace, submits topics, and follows a run over Server-Sent Events, with polling as a fallback."
        />
        <Connector label="HTTPS: JSON API + event stream" />
        <Box
          icon={<Server aria-hidden="true" className={iconClass} />}
          title="FastAPI application"
          text="Validates requests, enforces quotas and rate limits, stores jobs and events, streams progress and serves this interface."
        />
        <Connector label="queued jobs" />
        <Box
          icon={<Workflow aria-hidden="true" className={iconClass} />}
          title="Job runner"
          text="A bounded worker pool with a queue. Supports cooperative cancellation, time limits and recovery after restarts."
        />
        <Connector label="runs the pipeline" />
        <div className="rounded-[3px] border border-accent-line bg-accent-soft p-4">
          <p className="text-sm font-bold text-accent-soft-fg">The team, one agent after another</p>
          <ol className="mt-3 flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center">
            {TEAM.map(({ name }, index) => (
              <Fragment key={name}>
                {index > 0 && (
                  <li aria-hidden="true" className="flex justify-center text-accent-soft-fg">
                    <ArrowDown className="size-4 sm:hidden" />
                    <ArrowRight className="size-4 max-sm:hidden" />
                  </li>
                )}
                <li className="rounded-[3px] border border-line-strong bg-surface px-2 py-2 text-center text-sm font-semibold whitespace-nowrap text-fg sm:flex-auto">
                  {index + 1}. {name}
                </li>
              </Fragment>
            ))}
          </ol>
        </div>
        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          <Box
            icon={<Cpu aria-hidden="true" className={iconClass} />}
            title="LLM provider"
            text="Groq by default; Gemini, OpenRouter, Ollama or an OpenAI-compatible server instead or as a fallback."
          />
          <Box
            icon={<Search aria-hidden="true" className={iconClass} />}
            title="Web search"
            text="Serper (Google results) or Tavily, and OpenAlex for papers, with a fixed number of searches for each run."
          />
          <Box
            icon={<FileText aria-hidden="true" className={iconClass} />}
            title="Web pages"
            text="Opened only if search returned them: public addresses, text only, with limits for size and time."
          />
          <Box
            icon={<Database aria-hidden="true" className={iconClass} />}
            title="Storage"
            text="SQLite or Postgres: workspaces, and runs with their events and reports. Runs that are not pinned are deleted after a while."
          />
        </div>
      </div>
      <figcaption className="mt-4 flex items-start justify-center gap-2 text-center text-sm text-fg-muted">
        <Globe aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
        One process serves both the website and its API, which fits a single free hosting instance.
      </figcaption>
    </figure>
  );
}
