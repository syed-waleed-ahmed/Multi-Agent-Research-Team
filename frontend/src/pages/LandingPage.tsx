import { useId, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { GitHubMark } from "../components/layout/GitHubMark";
import { Button } from "../components/ui/Button";
import { Skeleton } from "../components/ui/Skeleton";
import { buttonClasses, sheetClasses } from "../components/ui/styles";
import { useMeta } from "../hooks/metaContext";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { cn } from "../lib/cn";
import { TEAM } from "../lib/team";
import { MIN_TOPIC_CHARS } from "../lib/types";

const SUGGESTIONS = [
  "How do vector databases support retrieval-augmented generation?",
  "Event sourcing vs. CRUD for an order-management service",
  "Practical patterns for rate limiting a public REST API",
];

const VALUE = [
  {
    title: "Written from pages, not from memory",
    text: "The report rests on sentences that were read on web pages during the run. Code copies the quotes and builds the links, so neither is made up by a model.",
  },
  {
    title: "Checked before you see it",
    text: "A second agent compares every statement with the sentences it cites. What does not hold is corrected or removed, and you can see what was changed.",
  },
  {
    title: "Honest about the gaps",
    text: "Questions that the pages did not answer are named at the end of the report instead of being filled with something plausible.",
  },
];

const STEPS = [
  { title: "Describe your topic", text: "Add instructions if you like, and pick a depth and a report style. You can read the plan first and change it." },
  { title: "Follow the work", text: "See the plan, every search and every page as the agents get to them." },
  { title: "Check what matters", text: "Click a number in the text to see the statement, the verdict and the quoted sentence, with a link to its place on the page." },
  { title: "Keep it", text: "Pin it in your workspace, download it as Markdown, JSON or BibTeX, or print it to PDF." },
];

const FEATURES = [
  { title: "Evidence for every statement", text: "The statement, the verdict and the quoted sentence next to each other." },
  { title: "Sources by kind", text: "Papers, authorities, documentation, news, blogs and forums are named as such." },
  { title: "Live view of the team", text: "Real events over Server-Sent Events, with polling as a fallback." },
  { title: "Code when it helps", text: "A short example for technical topics, and none where it would be padding." },
  { title: "Downloads", text: "The report as Markdown, the full record as JSON, and the sources as BibTeX." },
  { title: "Print to PDF", text: "A print layout with just the report and its sources." },
];

const WORKSPACE = [
  { title: "Projects", text: "Keep the runs on one subject together. A project has an objective and settings that its new runs start with." },
  { title: "The plan before the run", text: "Look at the questions and searches of the Planner first. Change them, add one or remove one." },
  { title: "Your own Researchers", text: "Add up to three that look at the topic from their own side, leave notes for the other agents, and name sites to use or to leave out." },
  { title: "Further questions", text: "Continue a finished run: the new report keeps what was found and adds the answers. Or put two reports side by side." },
  { title: "Sources", text: "Every page that your runs have read is listed once, with the runs that cited it." },
  { title: "Analytics", text: "Runs, confirmed statements, time and tokens, counted from the runs in your workspace." },
];

const STACK = [
  { name: "Python", role: "Agents, retrieval and fact check" },
  { name: "Groq", role: "Language models" },
  { name: "Serper / Tavily", role: "Web search" },
  { name: "PubMed / OpenAlex", role: "Papers" },
  { name: "FastAPI", role: "API and live event stream" },
  { name: "React", role: "This interface" },
  { name: "SQLite / Postgres", role: "Workspaces, runs and reports" },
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
    void navigate("/research/new", { state: { topic: trimmed, autoStart: true } });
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
        {TEAM.map(({ name, output, text }, index) => {
          const last = index === TEAM.length - 1;
          return (
            <li
              key={name}
              className="relative grid grid-cols-[2rem_minmax(0,1fr)] gap-x-4 pb-6 [--slip-gap:0rem] [--slip-top:2rem] [--slip-x:1rem] last:pb-0"
            >
              <span className="slip-mark" data-state="done">
                <span className="sr-only">Step </span>
                {index + 1}
              </span>
              {!last && <span aria-hidden="true" className="slip-spine" data-state="done" />}
              <div className="min-w-0">
                <h3 className="text-base leading-8 font-bold">{name}</h3>
                <p className="text-sm leading-6 text-fg-muted">{text}</p>
                <p className="mt-1 text-sm">
                  <span className="text-fg-subtle">{last ? "Delivers" : "Hands over"}</span>{" "}
                  <span className="font-semibold">{output}</span>
                </p>
              </div>
            </li>
          );
        })}
      </ol>
      <p className="border-t border-line px-5 py-3.5 text-sm leading-6 text-fg-muted">
        You follow every step live, then get the report with its evidence, sources and methodology.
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
              Research you can check, sentence by sentence
            </h1>
            <p className="mt-6 max-w-xl text-lg leading-8 text-fg-muted">
              A team of AI agents searches the web, reads the pages and writes a cited report. Before you see it, a
              fact-checker compares every statement with the page it cites.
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

      <section aria-labelledby="workspace-heading" className="border-t border-line bg-surface">
        <div className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-8 lg:py-20">
          <h2 id="workspace-heading" className={sectionHeading}>
            A workspace without an account
          </h2>
          <p className="mt-4 max-w-[60ch] text-[1.0625rem] leading-7 text-fg-muted">
            Your runs are collected in a workspace that a key in your browser opens. Save the key as a file to open the
            same workspace on another device.
          </p>
          <ul className="mt-10 grid gap-x-10 gap-y-8 sm:grid-cols-2 lg:grid-cols-3">
            {WORKSPACE.map(({ title, text }) => (
              <li key={title} className="border-t-2 border-fg pt-3">
                <h3 className="font-bold">{title}</h3>
                <p className="mt-1 text-[0.9375rem] leading-7 text-fg-muted">{text}</p>
              </li>
            ))}
          </ul>
          <Link to="/workspace" className={buttonClasses("secondary", "lg", "mt-10")}>
            Open your workspace
          </Link>
        </div>
      </section>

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
