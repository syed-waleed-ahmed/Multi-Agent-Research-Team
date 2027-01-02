import { TriangleAlert } from "lucide-react";
import { createContext, useContext, useMemo, type ComponentPropsWithoutRef, type ReactNode } from "react";
import ReactMarkdown, { type Components, type Options } from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import remarkGfm from "remark-gfm";
import { cn } from "../../lib/cn";
import { markCitations, type StatementIndex } from "../../lib/citations";
import { quotedText } from "../../lib/evidence";
import { normalizeUrl, safeHttpUrl } from "../../lib/format";
import { CopyButton } from "../ui/CopyButton";

/** Normalized URLs of report links that were not among the retrieved search results. */
const UnverifiedContext = createContext<ReadonlySet<string>>(new Set());

/** Normalized URL of each retrieved source and its 1-based number in the sources list. */
const SourceNumberContext = createContext<ReadonlyMap<string, number>>(new Map());

/** The quoted words by the link that opens a page at them. */
const QuoteContext = createContext<ReadonlyMap<string, string>>(new Map());

/** Opens the evidence for a citation, where there is a place to show it. */
export interface CitationAction {
  index: StatementIndex;
  /** The citation that is open: its statement and its address. */
  open: { statement: number; href: string } | null;
  onOpen: (statement: number, href: string, button: HTMLButtonElement) => void;
}
const CitationContext = createContext<CitationAction | null>(null);

interface HastNode {
  type: string;
  value?: string;
  tagName?: string;
  properties?: Record<string, unknown>;
  children?: HastNode[];
}

function hastText(node: HastNode | undefined): string {
  if (!node) return "";
  if (node.type === "text") return node.value ?? "";
  return (node.children ?? []).map(hastText).join("");
}

function codeLanguage(pre: HastNode | undefined): string | null {
  const code = pre?.children?.find((child) => child.tagName === "code");
  const className = code?.properties?.className;
  const classes = Array.isArray(className) ? className.map(String) : [];
  const language = classes.find((name) => name.startsWith("language-"));
  return language ? language.slice("language-".length) : null;
}

type Level = 1 | 2 | 3 | 4 | 5 | 6;

/** Report headings are rendered one level down so the page keeps a single h1. */
function heading(level: Level) {
  const Tag = `h${Math.min(level + 1, 6)}` as "h2" | "h3" | "h4" | "h5" | "h6";
  function Heading({ node: _node, className, ...props }: ComponentPropsWithoutRef<"h1"> & { node?: unknown }) {
    return <Tag className={cn(`md-h${level}`, className)} {...props} />;
  }
  return Heading;
}

function SafeLink({ node, href, children, ...props }: ComponentPropsWithoutRef<"a"> & { node?: unknown }) {
  const unverified = useContext(UnverifiedContext);
  const sourceNumbers = useContext(SourceNumberContext);
  const quotes = useContext(QuoteContext);
  const citations = useContext(CitationContext);
  const safe = safeHttpUrl(href);
  if (!safe) return <span>{children}</span>;
  const flagged = unverified.has(normalizeUrl(safe));
  const source = sourceNumbers.get(normalizeUrl(safe));
  const sourceTitle = source === undefined ? undefined : `Source ${source} in the list of retrieved sources`;
  const quote = quotedText(safe, quotes);
  // A citation such as [[2]](...) shows the number already.
  const isNumber = source !== undefined && hastText(node as HastNode | undefined).replace(/[[\]\s]/g, "") === String(source);
  const statement = (node as HastNode | undefined)?.properties?.dataStatement;
  if (citations && isNumber && typeof statement === "number") {
    const { open } = citations;
    return (
      <button
        type="button"
        className="cite"
        title={quote ? `“${quote}”` : undefined}
        aria-label={`Evidence from source ${source}`}
        aria-expanded={open?.statement === statement && open.href === safe}
        onClick={(event) => citations.onOpen(statement, safe, event.currentTarget)}
      >
        {children}
      </button>
    );
  }
  return (
    <>
      <a
        title={quote ? `“${quote}”` : isNumber ? sourceTitle : undefined}
        {...props}
        href={safe}
        target="_blank"
        rel="noopener noreferrer nofollow"
        // The line goes through under the brackets of a number, which would cut it into pieces.
        className={cn("print-url", isNumber && "[text-decoration-skip-ink:none]")}
      >
        {children}
      </a>
      {source !== undefined && !isNumber && (
        <sup className="cite-mark" title={sourceTitle}>
          <span className="sr-only"> (source </span>
          {source}
          <span className="sr-only">)</span>
        </sup>
      )}
      {flagged && (
        <span
          className="ml-0.5 inline-flex translate-y-0.5 text-warning"
          title="Not found in retrieved search results — verify before relying on it"
        >
          <TriangleAlert aria-hidden="true" className="size-3.5" />
          <span className="sr-only"> (not found in retrieved search results; verify before relying on it)</span>
        </span>
      )}
    </>
  );
}

function SafeImage({ node: _node, src, alt }: ComponentPropsWithoutRef<"img"> & { node?: unknown }) {
  // External images are not loaded (privacy and Content-Security-Policy); link to them instead.
  const safe = typeof src === "string" ? safeHttpUrl(src) : null;
  const label = alt?.trim() ? `Image: ${alt}` : "Image";
  if (!safe) return <span className="text-fg-muted">[{label}]</span>;
  return (
    <a href={safe} target="_blank" rel="noopener noreferrer nofollow">
      [{label}]
    </a>
  );
}

function CodeBlock({ node, children }: ComponentPropsWithoutRef<"pre"> & { node?: unknown }) {
  const hast = node as HastNode | undefined;
  const language = codeLanguage(hast);
  return (
    <div className="code-block overflow-hidden rounded-[3px] border border-line">
      <div className="flex items-center justify-between gap-2 border-b border-line bg-surface-muted px-3 py-1">
        <span className="font-mono text-xs text-fg-subtle">{language ?? "code"}</span>
        <CopyButton text={hastText(hast).replace(/\n$/, "")} />
      </div>
      {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a long line scrolls with the arrow keys */}
      <pre tabIndex={0}>{children}</pre>
    </div>
  );
}

function Table({ node: _node, ...props }: ComponentPropsWithoutRef<"table"> & { node?: unknown }) {
  return (
    // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a wide table scrolls with the arrow keys
    <div role="group" aria-label="Table" tabIndex={0} className="table-wrap">
      <table {...props} />
    </div>
  );
}

const COMPONENTS: Components = {
  h1: heading(1),
  h2: heading(2),
  h3: heading(3),
  h4: heading(4),
  h5: heading(5),
  h6: heading(6),
  a: SafeLink,
  img: SafeImage,
  pre: CodeBlock,
  table: Table,
};

/** Only absolute http(s) links survive; everything else renders as plain text. */
function urlTransform(url: string): string {
  return safeHttpUrl(url) ?? "";
}

const REMARK_PLUGINS: Options["remarkPlugins"] = [remarkGfm];
const HIGHLIGHT: NonNullable<Options["rehypePlugins"]>[number] = [rehypeHighlight, { detect: false }];

interface MarkdownProps {
  children: string;
  /** Links to flag as unverified (from the citation check). */
  unverifiedUrls?: readonly string[];
  /** URLs of the retrieved sources, in list order: links to them get the source number. */
  sourceUrls?: readonly string[];
  /** Quoted words by link (`quotesByLink`), shown when the pointer rests on a citation. */
  quotes?: ReadonlyMap<string, string>;
  /** Makes the numbers of the report buttons that show what they stand for. */
  citations?: CitationAction;
  className?: string;
}

const NO_QUOTES: ReadonlyMap<string, string> = new Map();

function numberSources(urls: readonly string[] | undefined): ReadonlyMap<string, number> {
  const numbers = new Map<string, number>();
  (urls ?? []).forEach((url, index) => {
    const key = normalizeUrl(url);
    if (!numbers.has(key)) numbers.set(key, index + 1);
  });
  return numbers;
}

/**
 * Renders model-written Markdown safely: raw HTML is never rendered (no
 * rehype-raw), links open in a new tab with `noopener noreferrer nofollow`.
 */
export function Markdown({
  children, unverifiedUrls, sourceUrls, quotes = NO_QUOTES, citations, className,
}: MarkdownProps): ReactNode {
  const unverified = useMemo(() => new Set((unverifiedUrls ?? []).map(normalizeUrl)), [unverifiedUrls]);
  const sourceNumbers = useMemo(() => numberSources(sourceUrls), [sourceUrls]);
  const index = citations?.index ?? null;
  const rehypePlugins = useMemo(() => [HIGHLIGHT, markCitations(index)], [index]);
  // Parsing is the slow part, and opening a citation does not change the text.
  const text = useMemo(
    () => (
      <ReactMarkdown
        remarkPlugins={REMARK_PLUGINS}
        rehypePlugins={rehypePlugins}
        components={COMPONENTS}
        urlTransform={urlTransform}
      >
        {children}
      </ReactMarkdown>
    ),
    [children, rehypePlugins],
  );
  return (
    <UnverifiedContext.Provider value={unverified}>
      <SourceNumberContext.Provider value={sourceNumbers}>
        <QuoteContext.Provider value={quotes}>
          <CitationContext.Provider value={citations ?? null}>
            <div className={cn("markdown", className)}>{text}</div>
          </CitationContext.Provider>
        </QuoteContext.Provider>
      </SourceNumberContext.Provider>
    </UnverifiedContext.Provider>
  );
}
