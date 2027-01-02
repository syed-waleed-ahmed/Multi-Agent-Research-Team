import { BookOpen } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { ArchitectureDiagram } from "../components/ArchitectureDiagram";
import { GitHubMark } from "../components/layout/GitHubMark";
import { CodeSnippet } from "../components/ui/CodeSnippet";
import { buttonClasses, textLinkClasses } from "../components/ui/styles";
import { useMeta } from "../hooks/metaContext";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { apiUrl } from "../lib/api";
import { TEAM } from "../lib/team";
import type { LimitsOut } from "../lib/types";

const SECTIONS = [
  { id: "architecture", label: "Architecture" },
  { id: "agents", label: "Agents" },
  { id: "workspace", label: "Workspace" },
  { id: "stack", label: "Tech stack" },
  { id: "self-hosting", label: "Self-hosting" },
  { id: "limits", label: "Free-tier limits" },
  { id: "api", label: "API" },
  { id: "license", label: "License & contributing" },
];

const STACK = [
  ["Python engine", "The agents, the search for passages, the fact check and the limits of a run. No agent framework."],
  ["Groq", "Default model provider (free tier). Gemini, OpenRouter, Ollama or any OpenAI-compatible server can be used too."],
  ["Serper / Tavily", "Web search APIs with free tiers; Serper returns Google results."],
  ["PubMed / OpenAlex", "Papers: PubMed articles through the official interface, and a search in OpenAlex if a key is set."],
  ["FastAPI + Uvicorn", "HTTP API, Server-Sent Events, quotas, security headers and static hosting."],
  ["SQLAlchemy + Alembic", "Persistence on SQLite (default) or Postgres, with migrations."],
  ["React + TypeScript", "This interface, built with Vite and styled with Tailwind CSS."],
] as const;

const ENV_VARS = [
  ["GROQ_API_KEY", "Required", "Groq API key (free at console.groq.com)."],
  ["SERPER_API_KEY", "Required*", "Serper key; or set TAVILY_API_KEY instead."],
  ["OPENALEX_API_KEY", "Optional", "Searches for papers too when the Planner asks for it (free at openalex.org)."],
  ["DATABASE_URL", "Optional", "Defaults to a local SQLite file. Use Postgres for persistent hosting."],
  ["JOBS_PER_IP_PER_HOUR / _PER_DAY", "Optional", "Per-visitor quotas (defaults 5 and 10)."],
  ["GLOBAL_JOBS_PER_DAY", "Optional", "Instance-wide daily cap (default 100)."],
  ["MAX_CONCURRENT_JOBS", "Optional", "Parallel runs (default 1; free LLM quotas are per account)."],
  ["WORKSPACE_RETENTION_DAYS", "Optional", "Days until a run that is not pinned is deleted (default 90)."],
  ["CORS_ORIGINS", "Optional", "Only for split hosting of the frontend on another origin."],
] as const;

const DEFAULT_REPO = "https://github.com/syed-waleed-ahmed/Multi-Agent-Research-Team";

function installSnippet(repo: string): string {
  const folder = repo.replace(/\/+$/, "").split("/").pop() || "Multi-Agent-Research-Team";
  return `git clone ${repo}.git
cd ${folder}
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\\Scripts\\activate
pip install -e ".[web]"
cp .env.example .env               # then add GROQ_API_KEY and SERPER_API_KEY`;
}

const BUILD = `cd frontend
npm ci
npm run build                      # writes frontend/dist, served by the backend
cd ..
research-team-web                  # http://localhost:8000`;

const DEV = `research-team-web                                   # API on :8000
cd frontend
API_PROXY_TARGET=http://127.0.0.1:8000 npm run dev  # UI with hot reload`;

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-heading`} className="scroll-mt-24">
      <h2 id={`${id}-heading`} className="text-[1.5rem] leading-tight font-extrabold tracking-[-0.02em] sm:text-[1.75rem]">
        {title}
      </h2>
      <div className="mt-4 space-y-4 text-base leading-7 text-fg-muted [&>p]:max-w-[68ch]">{children}</div>
    </section>
  );
}

/** A table that scrolls sideways on a small screen. */
function ScrollTable({ label, children }: { label: string; children: ReactNode }) {
  return (
    // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- it scrolls with the arrow keys
    <div role="region" aria-label={label} tabIndex={0} className="overflow-x-auto rounded-[3px] border border-line">
      {children}
    </div>
  );
}

function LimitsList({ limits, persistence }: { limits: LimitsOut | null; persistence: string | null }) {
  const minutes = limits ? Math.round(limits.job_timeout_seconds / 60) : null;
  return (
    <ul className="list-disc space-y-2 pl-5">
      <li>
        {limits ? (
          <>
            Each visitor can start up to <strong className="text-fg">{limits.jobs_per_ip_per_hour} runs per hour</strong> and{" "}
            <strong className="text-fg">{limits.jobs_per_ip_per_day} per day</strong>; the whole instance accepts up to{" "}
            {limits.global_jobs_per_day} runs per day.
          </>
        ) : (
          "Runs are limited per visitor (per hour and per day) and per instance (per day)."
        )}{" "}
        Repeating a recent identical request reuses its report without using quota.
      </li>
      <li>
        {limits
          ? `The plan of a run can be previewed up to ${limits.plans_per_ip_per_hour} times per hour. Previews do not count as runs.`
          : "Previews of a plan have a limit of their own and do not count as runs."}
      </li>
      <li>
        {limits
          ? `${limits.max_concurrent_jobs} ${limits.max_concurrent_jobs === 1 ? "run executes" : "runs execute"} at a time; others wait in a short queue, and each run stops after ${minutes} minute${minutes === 1 ? "" : "s"}.`
          : "A limited number of runs execute at a time; others wait in a short queue, and each run has a time limit."}
      </li>
      <li>
        The language-model provider's free tier has its own limits per minute and per day. When one is used up, a run can
        stop with a rate-limit error; it names the wait if the provider gives one.
      </li>
      <li>
        Free hosting instances sleep when idle. The first request after a pause can take up to a minute while the server
        wakes up.
      </li>
      <li>
        {persistence === "ephemeral"
          ? "This instance stores workspaces on an ephemeral disk: they are cleared when the server restarts. Download reports you want to keep."
          : "Runs are deleted after a while, unless they are pinned. The settings of your workspace name the number of days."}
      </li>
      <li>There is no uptime guarantee, and AI-generated reports can contain mistakes. Verify important facts.</li>
    </ul>
  );
}

export default function AboutPage() {
  const { meta } = useMeta();
  useDocumentTitle("About & docs");
  const repo = meta?.repository_url ?? null;

  return (
    <div className="mx-auto max-w-7xl px-4 py-12 sm:px-6 lg:px-8 lg:py-16">
      <div className="max-w-3xl">
        <h1 className="text-[2.25rem] leading-[1.05] font-extrabold tracking-[-0.03em] sm:text-[3rem]">
          How the research team works
        </h1>
        <p className="mt-5 text-lg leading-8 text-fg-muted">
          An open-source platform where AI agents research a topic on the web and deliver a report whose statements are
          checked against the pages they cite. This page explains the architecture, what each agent does, how the
          workspace is kept, how to run your own instance and what the free-tier limits mean.
        </p>
      </div>

      <div className="mt-12 grid gap-12 lg:grid-cols-[13rem_minmax(0,1fr)]">
        <nav aria-label="On this page" className="lg:sticky lg:top-24 lg:self-start">
          <p className="text-sm font-semibold text-fg">On this page</p>
          <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-2 text-sm lg:flex-col">
            {SECTIONS.map((section) => (
              <li key={section.id}>
                <a
                  href={`#${section.id}`}
                  className="text-fg-muted underline decoration-transparent underline-offset-4 hover:text-fg hover:decoration-accent-solid"
                >
                  {section.label}
                </a>
              </li>
            ))}
          </ul>
        </nav>

        <div className="min-w-0 space-y-16">
          <Section id="architecture" title="Architecture">
            <p>
              A single FastAPI process serves the API and this interface. Submitted topics become persisted jobs that a
              bounded worker pool runs one by one. The steps of a run and their limits are fixed in code; the models
              decide what to ask, what to select and how to word it. Every step is stored as an event and streamed to
              the browser as it happens.
            </p>
            <ArchitectureDiagram />
          </Section>

          <Section id="agents" title="Agent responsibilities">
            <ol>
              {TEAM.map((agent, index) => {
                const last = index === TEAM.length - 1;
                return (
                  <li
                    key={agent.name}
                    className="relative grid grid-cols-[2rem_minmax(0,1fr)] gap-x-4 pb-8 [--slip-gap:0rem] [--slip-top:2rem] [--slip-x:1rem] last:pb-0"
                  >
                    <span className="slip-mark" data-state="done">
                      <span className="sr-only">Step </span>
                      {index + 1}
                    </span>
                    {!last && <span aria-hidden="true" className="slip-spine" data-state="done" />}
                    <div className="min-w-0">
                      <h3 className="text-base leading-8 font-bold text-fg">{agent.name}</h3>
                      <p className="max-w-[68ch]">{agent.text}</p>
                      <ul className="mt-1 max-w-[68ch] list-disc space-y-1.5 pl-4 text-[0.9375rem] leading-7 marker:text-accent">
                        {agent.points.map((point) => (
                          <li key={point}>{point}</li>
                        ))}
                      </ul>
                    </div>
                  </li>
                );
              })}
            </ol>
          </Section>

          <Section id="workspace" title="Workspace">
            <p>
              Runs, reports, projects and the settings of your team belong to a workspace. There is no account: your
              browser makes a secret key and sends it with every request, and the server stores only a fingerprint of
              it. Whoever has the key has the workspace, and a lost key cannot be sent again.
            </p>
            <ul className="max-w-[68ch] list-disc space-y-2 pl-5">
              <li>The recovery file holds the key. It opens the workspace on another device.</li>
              <li>A run can be read by everybody who has its link, and changed only from its workspace.</li>
              <li>Runs are deleted after a set number of days. A pinned run stays until you delete it, or until nobody has opened the workspace for 180 days.</li>
              <li>
                A run that was stopped by an error can often be resumed within three days. It repeats nothing that it
                already had, and it does not count as a new run.
              </li>
              <li>You can delete the whole workspace from the server at any time.</li>
            </ul>
            <Link to="/settings" className={textLinkClasses}>
              Settings of your workspace
            </Link>
          </Section>

          <Section id="stack" title="Tech stack">
            <ScrollTable label="Components and their role">
              <table className="w-full text-left text-sm">
                <thead className="bg-surface-muted text-fg">
                  <tr>
                    <th scope="col" className="px-4 py-2.5 font-semibold">
                      Component
                    </th>
                    <th scope="col" className="px-4 py-2.5 font-semibold">
                      Role
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line bg-surface">
                  {STACK.map(([name, role]) => (
                    <tr key={name}>
                      <th scope="row" className="px-4 py-2.5 font-medium whitespace-nowrap text-fg">
                        {name}
                      </th>
                      <td className="px-4 py-2.5">{role}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </ScrollTable>
          </Section>

          <Section id="self-hosting" title="Self-hosting quick start">
            <p>
              You need Python 3.10+, Node.js 22+, a free{" "}
              <a href="https://console.groq.com/keys" target="_blank" rel="noopener noreferrer" className={textLinkClasses}>
                Groq API key
              </a>{" "}
              and a free{" "}
              <a href="https://serper.dev" target="_blank" rel="noopener noreferrer" className={textLinkClasses}>
                Serper API key
              </a>
              .
            </p>
            <h3 className="text-base font-bold text-fg">1. Install the backend</h3>
            <CodeSnippet code={installSnippet(repo ?? DEFAULT_REPO)} />
            <h3 className="text-base font-bold text-fg">2. Build the interface and start the server</h3>
            <CodeSnippet code={BUILD} />
            <h3 className="text-base font-bold text-fg">Developing the interface</h3>
            <CodeSnippet code={DEV} />
            <h3 className="text-base font-bold text-fg">Main settings</h3>
            <ScrollTable label="Main settings">
              <table className="w-full text-left text-sm">
                <thead className="bg-surface-muted text-fg">
                  <tr>
                    <th scope="col" className="px-4 py-2.5 font-semibold">
                      Variable
                    </th>
                    <th scope="col" className="px-4 py-2.5 font-semibold">
                      Needed
                    </th>
                    <th scope="col" className="px-4 py-2.5 font-semibold">
                      Purpose
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line bg-surface">
                  {ENV_VARS.map(([name, needed, purpose]) => (
                    <tr key={name}>
                      <th scope="row" className="px-4 py-2.5 font-mono text-xs font-medium text-fg">
                        {name}
                      </th>
                      <td className="px-4 py-2.5 whitespace-nowrap">{needed}</td>
                      <td className="px-4 py-2.5">{purpose}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </ScrollTable>
            <p className="text-sm">
              The full list, including fallback providers and every abuse limit, is documented in{" "}
              <code className="rounded-[3px] bg-surface-muted px-1 py-0.5 font-mono text-[0.85em] text-fg">.env.example</code>.
            </p>
          </Section>

          <Section id="limits" title="Free-tier limits, honestly">
            <p>
              This public instance runs on free tiers of hosting, model inference and web search. To keep it available for
              everyone, it enforces limits:
            </p>
            <LimitsList limits={meta?.limits ?? null} persistence={meta?.persistence ?? null} />
          </Section>

          <Section id="api" title="API">
            <p>
              Everything the interface does is available over a versioned JSON API under{" "}
              <code className="rounded-[3px] bg-surface-muted px-1 py-0.5 font-mono text-[0.85em] text-fg">/api/v1</code>: submit a
              topic, follow its events, read the result and download it as Markdown, JSON or BibTeX. Requests for a workspace
              carry its key in the header{" "}
              <code className="rounded-[3px] bg-surface-muted px-1 py-0.5 font-mono text-[0.85em] text-fg">X-Workspace-Key</code>.
              Errors always use the same envelope with a stable code and a user-safe message.
            </p>
            {meta?.api_docs && (
              <a href={apiUrl("/api/docs")} className={buttonClasses("secondary")}>
                <BookOpen aria-hidden="true" className="size-4" />
                Interactive API docs
              </a>
            )}
          </Section>

          <Section id="license" title="License & contributing">
            <p>
              The project is released under the MIT License. Bug reports, ideas and pull requests are welcome — the
              contributing guide explains the development setup and checks.
            </p>
            {repo && (
              <div className="flex flex-wrap gap-3">
                <a href={repo} target="_blank" rel="noopener noreferrer" className={buttonClasses("primary")}>
                  <GitHubMark className="size-4" />
                  Repository
                </a>
                <a
                  href={`${repo}/blob/main/CONTRIBUTING.md`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className={buttonClasses("secondary")}
                >
                  Contributing guide
                </a>
                <a
                  href={`${repo}/blob/main/LICENSE`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className={buttonClasses("secondary")}
                >
                  MIT License
                </a>
              </div>
            )}
          </Section>
        </div>
      </div>
    </div>
  );
}
