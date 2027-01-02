/** What two reports have in common: the pages they cite, and what each one says about them. */
import { normalizeUrl } from "./format";
import type { EvidenceOut, PageOut, StatementOut } from "./types";

export interface SharedPage {
  page: PageOut;
  /** The statements of each report that cite the page. */
  first: StatementOut[];
  second: StatementOut[];
}

export interface Comparison {
  shared: SharedPage[];
  onlyFirst: PageOut[];
  onlySecond: PageOut[];
}

/** The cited pages of a report with the statements that rest on each. */
function citedPages(evidence: EvidenceOut): Map<string, { page: PageOut; statements: StatementOut[] }> {
  const pages = new Map(
    evidence.sources
      .filter((page) => page.number !== null)
      .map((page) => [normalizeUrl(page.url), { page, statements: [] as StatementOut[] }]),
  );
  const urls = new Map(
    evidence.findings.map((finding) => [finding.id, finding.quotes.map((quote) => normalizeUrl(quote.url))]),
  );
  for (const statement of evidence.statements) {
    if (statement.outcome === "removed") continue;
    for (const url of new Set(statement.findings.flatMap((id) => urls.get(id) ?? []))) {
      pages.get(url)?.statements.push(statement);
    }
  }
  return pages;
}

export function compareEvidence(first: EvidenceOut, second: EvidenceOut): Comparison {
  const a = citedPages(first);
  const b = citedPages(second);
  const shared: SharedPage[] = [];
  const onlyFirst: PageOut[] = [];
  for (const [url, { page, statements }] of a) {
    const other = b.get(url);
    if (other) shared.push({ page, first: statements, second: other.statements });
    else onlyFirst.push(page);
  }
  const onlySecond = [...b].filter(([url]) => !a.has(url)).map(([, { page }]) => page);
  return { shared, onlyFirst, onlySecond };
}
