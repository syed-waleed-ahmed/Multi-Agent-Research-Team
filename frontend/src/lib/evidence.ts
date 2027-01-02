/** Reading aids for the evidence of a report (`EvidenceOut`). */
import { normalizeUrl, safeHttpUrl } from "./format";
import type { EvidenceOut, FindingOut, PageOut, StatementOut, StatementOutcome } from "./types";

export function countOutcomes(statements: readonly StatementOut[]): Record<StatementOutcome, number> {
  const counts = { supported: 0, corrected: 0, unchecked: 0, removed: 0 };
  for (const { outcome } of statements) {
    if (Object.hasOwn(counts, outcome)) counts[outcome] += 1;
  }
  return counts;
}

/** Statements under their headings, in the order of the report. */
export function bySection(statements: readonly StatementOut[]): { section: string; statements: StatementOut[] }[] {
  const groups: { section: string; statements: StatementOut[] }[] = [];
  for (const statement of statements) {
    const last = groups.at(-1);
    if (last?.section === statement.section) last.statements.push(statement);
    else groups.push({ section: statement.section, statements: [statement] });
  }
  return groups;
}

export function findingsById(evidence: EvidenceOut): ReadonlyMap<number, FindingOut> {
  return new Map(evidence.findings.map((finding) => [finding.id, finding]));
}

export function pagesByUrl(evidence: EvidenceOut): ReadonlyMap<string, PageOut> {
  return new Map(evidence.sources.map((page) => [normalizeUrl(page.url), page]));
}

/** The quoted words by the address that opens a page at them. */
export function quotesByLink(evidence: EvidenceOut): ReadonlyMap<string, string> {
  const quotes = new Map<string, string>();
  for (const { text, link } of evidence.findings.flatMap((finding) => finding.quotes)) {
    const safe = safeHttpUrl(link);
    if (safe) quotes.set(safe, text);
  }
  return quotes;
}

const DIRECTIVE = "#:~:";

/** One address for each quote of a citation: a link can open its page at several of them. */
export function linkParts(href: string): string[] {
  const [page, directives] = href.split(DIRECTIVE);
  return directives ? directives.split("&").map((directive) => `${page}${DIRECTIVE}${directive}`) : [];
}

/** The words a citation points at. */
export function quotedText(href: string, quotes: ReadonlyMap<string, string>): string | null {
  const found = linkParts(href).map((link) => quotes.get(link));
  return found.filter(Boolean).join(" … ") || null;
}

/** The fact-checker's objection as sentences: "contradicted: X; not stated: Y". */
export function describeProblem(problem: string): string {
  const text = problem
    .replace(/(^|; )contradicted: /g, "$1Contradicted by the page: ")
    .replace(/(^|; )not stated: /g, "$1Not on the page: ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}
