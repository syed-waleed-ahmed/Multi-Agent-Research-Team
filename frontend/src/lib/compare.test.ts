import { describe, expect, it } from "vitest";
import { compareEvidence } from "./compare";
import type { EvidenceOut, PageOut, StatementOut } from "./types";

const page = (url: string, number: number | null): PageOut => ({
  number,
  url,
  title: url,
  kind: "web",
  published: null,
  problem: "",
});
const statement = (text: string, finding: number, outcome: StatementOut["outcome"] = "supported"): StatementOut => ({
  text,
  section: "",
  outcome,
  findings: [finding],
  before: "",
  problem: "",
});

/** A report that says one thing about each page. */
function evidence(pages: PageOut[], statements: StatementOut[]): EvidenceOut {
  return {
    questions: [],
    sources: pages,
    findings: pages.map(({ url }, id) => ({ id, question: 0, statement: "", quotes: [{ url, text: "", link: url }] })),
    statements,
  };
}

describe("compareEvidence", () => {
  it("puts the statements of both reports next to the page they share", () => {
    const first = evidence(
      [page("https://www.a.org/x/", 1), page("https://b.org/", 2)],
      [statement("First on A", 0), statement("Gone", 0, "removed"), statement("First on B", 1)],
    );
    const second = evidence(
      [page("https://a.org/x", 3), page("https://c.org/", 1), page("https://b.org/", null)],
      [statement("Second on A", 0)],
    );
    const { shared, onlyFirst, onlySecond } = compareEvidence(first, second);
    expect(shared).toHaveLength(1);
    expect(shared[0]?.first.map((one) => one.text)).toEqual(["First on A"]);
    expect(shared[0]?.second.map((one) => one.text)).toEqual(["Second on A"]);
    // B was read for the second report, but not cited in it.
    expect(onlyFirst.map((one) => one.url)).toEqual(["https://b.org/"]);
    expect(onlySecond.map((one) => one.url)).toEqual(["https://c.org/"]);
  });
});
