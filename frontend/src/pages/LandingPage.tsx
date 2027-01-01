import { useId, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { GitHubMark } from "../components/layout/GitHubMark";
import { Button } from "../components/ui/Button";
import { Skeleton } from "../components/ui/Skeleton";
import { buttonClasses, sheetClasses } from "../components/ui/styles";
import { useMeta } from "../hooks/metaContext";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { cn } from "../lib/cn";
import { MIN_TOPIC_CHARS } from "../lib/types";

const SUGGESTIONS = [
  "How do vector databases support retrieval-augmented generation?",
  "Event sourcing vs. CRUD for an order-management service",
  "Practical patterns for rate limiting a public REST API",
];

const AGENTS = [
  {
    name: "Research Agent",
    output: "Sourced research notes",
    text: "Plans targeted web searches (2, 4 or 6 depending on depth), reads the results and writes notes that keep every source URL.",
  },
  {
    name: "Coding Agent",
    output: "Code examples",
    text: "Turns the findings into practical code and implementation notes, so the report is something you can act on.",
  },
  {
    name: "Manager Agent",
    output: "Final cited report",
    text: "Reviews the notes and code, resolves gaps and writes the final Markdown report in the style you chose, with references.",
  },
];

const VALUE = [
  {
    title: "Sourced, not just generated",
    text: "Every link in the report is checked against the pages search actually returned. Links that were not retrieved are flagged so you know what to verify.",
  },
  {
    title: "Practical by default",
    text: "A dedicated agent writes code examples and implementation notes instead of leaving you with a summary of a summary.",
  },
  {
    title: "Transparent while it works",
    text: "Watch each agent start and finish, every search query and model request, retries and provider fallbacks, as they really happen.",
  },
];

const STEPS = [
  { title: "Describe your topic", text: "Add optional instructions, pick a depth and a report style." },
  { title: "Agents run in sequence", text: "Research, then code, then review, streamed live to your browser." },
  { title: "Review with evidence", text: "Read the report next to its sources and the citation check." },
  { title: "Keep it", text: "Copy it, download Markdown or JSON, or print it to PDF." },
];

const FEATURES = [
  { title: "Live agent view", text: "Real progress events over Server-Sent Events, with a polling fallback." },
  { title: "Cited sources with citation check", text: "Retrieved sources listed with their queries; unretrieved links flagged." },
  { title: "Code examples", text: "Highlighted, copyable code blocks from the Coding Agent." },
  { title: "Markdown & JSON download", text: "The report with sources and methodology, or the full structured result." },
  { title: "Print to PDF", text: "A print layout with just the report and its sources." },
  { title: "Open source (MIT)", text: "Read the code, self-host it, change it." },
  { title: "Free-tier friendly", text: "Per-visitor quotas, a job queue and reuse of identical recent requests." },
];

const STACK = [
  { name: "CrewAI", role: "Agent orchestration" },
  { name: "Groq", role: "LLM inference" },
  { name: "Serper / Tavily", role: "Web search" },
  { name: "FastAPI", role: "API and live event stream" },
  { name: "React", role: "This interface" },
  { name: "SQLite / Postgres", role: "Job and result storage" },
];

const sectionHeading = "text-[1.75rem] leading-tight font-extrabold tracking-tight sm:text-[2.25rem]";

function HeroForm() {
  const navigate = useNavigate();
  const { meta } = useMeta();
  const ids = useId();
  const [topic, setTopic] = useState("");
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = topic.trim();
    if (trimmed.length < MIN_TOPIC_CHARS) {
      setError(`Enter a topic of at least ${MIN_TOPIC_CHARS} characters.`);
      inputRef.current?.focus();
      return;
    }
    void navigate("/research", { state: { topic: trimmed, autoStart: true } });
  };

  return (
    <form onSubmit={onSubmit} noValidate className="mt-9 max-w-xl">
      <label htmlFor={`${ids}-topic`} className="text-sm font-semibold">
        Research topic
      </label>
      <div className="mt-2 flex flex-col gap-2 rounded-md border border-line-strong bg-surface p-1.5 focus-within:border-accent-line focus-within:outline-2 focus-within:outline-ring sm:flex-row">
        <input
          ref={inputRef}
          id={`${ids}-topic`}
          type="text"
          name="topic"
          value={topic}
          maxLength={meta?.limits.max_topic_chars}
          onChange={(event) => {
            setTopic(event.target.value);
            if (error) setError(null);
          }}
          placeholder="What do you want to research?"
          aria-invalid={error !== null || undefined}
          aria-describedby={error ? `${ids}-error` : undefined}
          className="h-12 w-full min-w-0 flex-1 bg-transparent px-3 text-base text-fg placeholder:text-fg-subtle focus:outline-none"
        />
        <Button type="submit" size="lg" className="sm:w-auto">
          Start research
        </Button>
      </div>
      {error && (
        <p id={`${ids}-error`} className="mt-2 text-sm text-danger">
          {error}
        </p>
      )}
      <div className="mt-5 text-sm">
        <p className="text-fg-subtle">Or start from one of these:</p>
        <ul className="mt-1.5 space-y-1">
          {SUGGESTIONS.map((suggestion) => (
            <li key={suggestion}>
              <button
                type="button"
                onClick={() => {
                  setTopic(suggestion);
                  setError(null);
                }}
                className="rounded-[3px] text-left text-fg-muted underline decoration-line-strong underline-offset-4 transition-colors hover:text-fg hover:decoration-accent-solid"
              >
                {suggestion}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </form>
  );
}

/** The routing slip of a run: who works on it, in which order, and what each hands on. */
function RoutingSlip() {
  return (
    <div role="group" aria-labelledby="flow-heading" className={cn(sheetClasses, "self-start")}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-b border-line px-5 py-3">
        <h2 id="flow-heading" className="text-sm font-semibold">
          How a run flows
        </h2>
        <p className="text-sm text-fg-muted">One agent at a time</p>
      </div>
      <ol className="px-5 pt-5 pb-6">
        {AGENTS.map(({ name, output, text }, index) => {
          const last = index === AGENTS.length - 1;
          return (
            <li
              key={name}
              className="relative grid grid-cols-[2rem_minmax(0,1fr)] gap-x-4 pb-7 [--slip-gap:0rem] [--slip-top:2rem] [--slip-x:1rem] last:pb-0"
            >
              <span className="slip-mark" data-state="done">
                <span className="sr-only">Step </span>
                {index + 1}
              </span>
              {!last && <span aria-hidden="true" className="slip-spine" data-state="done" />}
              <div className="min-w-0">
                <h3 className="text-base leading-8 font-bold">{name}</h3>
                <p className="text-sm leading-6 text-fg-muted">{text}</p>
                <p className="mt-2 text-sm">
                  <span className="text-fg-subtle">{last ? "Delivers" : "Hands over"}</span>{" "}
                  <span className="font-semibold">{output}</span>
                </p>
              </div>
            </li>
          );
        })}
      </ol>
      <p className="border-t border-line px-5 py-3.5 text-sm leading-6 text-fg-muted">
        You follow every step live, then get the report with its sources, citation check and methodology.
      </p>
    </div>
  );
}

export default function LandingPage() {
  const { meta } = useMeta();
  useDocumentTitle(null);

  return (
    <>
      <section aria-labelledby="hero-heading">
        <div className="mx-auto grid max-w-7xl gap-12 px-4 pt-12 pb-16 sm:px-6 md:pt-16 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] lg:gap-16 lg:px-8 lg:pt-20 lg:pb-24">
          <div className="min-w-0">
            <h1
              id="hero-heading"
              className="text-[2.5rem] leading-[1.03] font-extrabold tracking-[-0.035em] sm:text-[3.25rem] lg:text-[3.75rem]"
            >
              Research any topic with a team of AI agents
            </h1>
            <p className="mt-6 max-w-xl text-lg leading-8 text-fg-muted">
              A Research Agent searches the web and takes sourced notes, a Coding Agent writes practical examples, and
              a Manager Agent turns it all into a cited report. You watch every step as it happens.
            </p>
            <HeroForm />
          </div>
          <RoutingSlip />
        </div>
      </section>

      <section aria-labelledby="value-heading" className="border-t border-line">
        <div className="mx-auto grid max-w-7xl gap-10 px-4 py-16 sm:px-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.5fr)] lg:gap-16 lg:px-8 lg:py-20">
          <div>
            <h2 id="value-heading" className={sectionHeading}>
              A research assistant that shows its work
            </h2>
            <p className="mt-4 max-w-[42ch] text-[1.0625rem] leading-7 text-fg-muted">
              Language models write fluent text whether or not they know the answer. This platform keeps the evidence
              next to the answer, so you can judge it.
            </p>
          </div>
          <dl className="divide-y divide-line border-y border-line">
            {VALUE.map(({ title, text }) => (
              <div key={title} className="grid gap-x-8 gap-y-1.5 py-5 sm:grid-cols-[13rem_minmax(0,1fr)]">
                <dt className="font-bold">{title}</dt>
                <dd className="text-[0.9375rem] leading-7 text-fg-muted">{text}</dd>
              </div>
            ))}
          </dl>
        </div>
      </section>

      <section aria-labelledby="how-heading" className="border-t border-line bg-surface">
        <div className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-8 lg:py-20">
          <h2 id="how-heading" className={sectionHeading}>
            From question to report in four steps
          </h2>
          <ol className="mt-10 grid gap-x-10 gap-y-8 sm:grid-cols-2 lg:grid-cols-4">
            {STEPS.map((step, index) => (
              <li key={step.title}>
                <span className="block text-[2rem] leading-none font-extrabold text-accent tabular-nums">
                  {index + 1}
                </span>
                <h3 className="mt-3 font-bold">{step.title}</h3>
                <p className="mt-1.5 text-[0.9375rem] leading-7 text-fg-muted">{step.text}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <div className="border-t border-line">
        <div className="mx-auto grid max-w-7xl gap-16 px-4 py-16 sm:px-6 lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)] lg:px-8 lg:py-20">
          <section aria-labelledby="features-heading">
            <h2 id="features-heading" className={sectionHeading}>
              What you get with every run
            </h2>
            <ul className="mt-8 grid gap-x-10 gap-y-6 sm:grid-cols-2">
              {FEATURES.map(({ title, text }) => (
                <li key={title} className="border-t-2 border-fg pt-3">
                  <h3 className="font-bold">{title}</h3>
                  <p className="mt-1 text-[0.9375rem] leading-7 text-fg-muted">{text}</p>
                </li>
              ))}
            </ul>
          </section>

          <section aria-labelledby="stack-heading">
            <h2 id="stack-heading" className={sectionHeading}>
              Built on open, swappable components
            </h2>
            <p className="mt-4 text-[0.9375rem] leading-7 text-fg-muted">
              Free tiers of hosted services by default. Model and search providers can be swapped through
              configuration.
            </p>
            <dl className="mt-6 divide-y divide-line border-y border-line">
              {STACK.map((item) => (
                <div key={item.name} className="flex items-baseline justify-between gap-4 py-3">
                  <dt className="font-bold">{item.name}</dt>
                  <dd className="text-right text-[0.9375rem] text-fg-muted">{item.role}</dd>
                </div>
              ))}
            </dl>
          </section>
        </div>
      </div>

      <section aria-labelledby="oss-heading" className="border-t border-line">
        <div className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-8 lg:py-20">
          <h2 id="oss-heading" className={sectionHeading}>
            Open source and self-hostable
          </h2>
          <p className="mt-4 max-w-[60ch] text-[1.0625rem] leading-7 text-fg-muted">
            This instance runs on free tiers with shared quotas. Run your own with free Groq and Serper keys: the
            backend, the agents and this interface are all MIT licensed.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            {meta ? (
              <a href={meta.repository_url} target="_blank" rel="noopener noreferrer" className={buttonClasses("primary", "lg")}>
                <GitHubMark className="size-4.5" />
                View on GitHub
              </a>
            ) : (
              <Skeleton className="h-12 w-44" />
            )}
            <Link to="/about" className={buttonClasses("secondary", "lg")}>
              Self-hosting guide
            </Link>
          </div>
        </div>
      </section>
    </>
  );
}
