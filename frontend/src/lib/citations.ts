/**
 * From a number in the report to the statement in front of it.
 *
 * The report is Markdown whose links open a page at the quoted words; the evidence lists each
 * statement with the findings it cites. A number belongs to a statement that cites the same
 * words; where several do, the text in front of the number decides.
 */
import { safeHttpUrl } from "./format";
import { linkParts } from "./evidence";
import type { EvidenceOut } from "./types";

const plain = (text: string) => text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");

export interface StatementIndex {
  /** Position in `evidence.statements` of what a citation stands for; -1 if it is unknown. */
  find: (href: string, before: string) => number;
}

export function indexStatements({ statements, findings }: EvidenceOut): StatementIndex {
  const links = new Map(
    findings.map(({ id, quotes }) => [id, quotes.map((quote) => safeHttpUrl(quote.link) ?? quote.link)]),
  );
  /** Statements in the report by each address they cite. */
  const citing = new Map<string, number[]>();
  const texts = statements.map((statement) => plain(statement.text));
  statements.forEach((statement, position) => {
    if (statement.outcome === "removed") return;
    for (const link of new Set(statement.findings.flatMap((id) => links.get(id) ?? []))) {
      citing.set(link, [...(citing.get(link) ?? []), position]);
    }
  });

  return {
    find(href, before) {
      const candidates = new Set(linkParts(href).flatMap((link) => citing.get(link) ?? []));
      const front = plain(before);
      let best = -1;
      let nearest = -1;
      for (const position of candidates) {
        const text = texts[position] ?? "";
        const at = front.lastIndexOf(text);
        // A cell of a table is listed with its row and column in front: "Cost, 2024: 3 USD".
        const isCell = front !== "" && text.endsWith(front);
        const near = at >= 0 ? at + text.length : isCell ? front.length : 0;
        if (near > nearest) {
          nearest = near;
          best = position;
        }
      }
      return best;
    },
  };
}

interface Node {
  type: string;
  value?: string;
  tagName?: string;
  properties?: Record<string, unknown>;
  children?: Node[];
}

const BLOCKS = new Set(["p", "li", "td", "th", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6"]);

/** rehype plugin: writes the position of its statement on every link that cites one. */
export function markCitations(index: StatementIndex | null) {
  return () => (tree: Node) => {
    if (!index) return;
    let before = "";
    const visit = (node: Node) => {
      if (node.type === "text") {
        before += node.value ?? "";
        return;
      }
      const block = BLOCKS.has(node.tagName ?? "");
      if (block) before = "";
      const href = node.tagName === "a" ? node.properties?.href : undefined;
      if (typeof href === "string") {
        const position = index.find(href, before);
        if (position >= 0) node.properties = { ...node.properties, dataStatement: position };
        // The number itself is not part of the sentence.
        return;
      }
      node.children?.forEach(visit);
      if (block) before = "";
    };
    visit(tree);
  };
}
