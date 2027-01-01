import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { EvidenceOut, ResultOut, StatementOut } from "../../lib/types";
import { CheckSummary } from "./CheckSummary";
import ResultsView from "./ResultsView";

const PAGE = "https://docs.example.org/guide";
const LINK = `${PAGE}#:~:text=The%20default%20is%2040.`;

function statement(overrides: Partial<StatementOut>): StatementOut {
  return { text: "The default is 40.", section: "Findings", outcome: "supported", findings: [1], before: "", problem: "", ...overrides };
}

const EVIDENCE: EvidenceOut = {
  questions: [{ text: "What is the default?", query: "default value", gap: "Why it is 40" }],
  sources: [
    { number: 1, url: PAGE, title: "The guide", kind: "documentation", published: "2026-03-01", problem: "" },
    { number: null, url: "https://blog.example.com/post", title: "A post", kind: "blog", published: null, problem: "" },
    { number: null, url: "https://closed.example.net/", title: "Closed", kind: null, published: null, problem: "HTTP 403" },
  ],
  findings: [
    { id: 1, question: 0, statement: "The default is 40.", quotes: [{ url: PAGE, text: "The default is 40.", link: LINK }] },
  ],
  statements: [
    statement({ outcome: "corrected", before: "The default is 400.", problem: "contradicted: The default is 400." }),
    statement({ text: "Everyone uses it.", outcome: "removed", problem: "not stated: Everyone uses it." }),
  ],
};

function result(overrides: Partial<ResultOut> = {}): ResultOut {
  return {
    job_id: "a",
    topic: "T",
    report_markdown: `# T\n\nThe default is 40 [[1]](${LINK}).`,
    document_markdown: "",
    research_notes: "",
    code_examples: "",
    methodology_markdown: "## How this report was made",
    sources: [{ title: "The guide", url: PAGE, snippet: "", published: null, provider: "serper", query: "default value" }],
    citation_check: { matched: [PAGE], unmatched: [] },
    search_queries: ["default value"],
    model: "m",
    provider: "Groq",
    duration_seconds: 60,
    token_usage: {},
    truncated: false,
    evidence: EVIDENCE,
    created_at: "2027-01-01T00:00:00Z",
    ...overrides,
  };
}

describe("a checked report", () => {
  it("leads from the summary to every statement, its correction and its quote", () => {
    render(<ResultsView result={result()} jobId="a" ephemeral={false} />);
    expect(screen.getByTestId("check-summary")).toHaveTextContent(
      "confirmed 1 of 1 statement against the pages they cite. Before that, 1 statement was corrected and 1 statement was removed.",
    );

    fireEvent.click(screen.getByRole("button", { name: "Statements and quotes" }));
    expect(screen.getByRole("tab", { name: "Evidence (2)" })).toHaveFocus();
    const panel = screen.getByRole("tabpanel", { name: "Evidence (2)" });
    expect(panel).toHaveTextContent("First version: “The default is 400.”");
    expect(panel).toHaveTextContent("The page says something else: The default is 400.");
    expect(within(panel).getAllByRole("link", { name: /The guide/ })[0]).toHaveAttribute("href", LINK);
    expect(panel).toHaveTextContent("Not answered by the pages: Why it is 40");

    fireEvent.click(within(panel).getByRole("button", { name: /^Removed/ }));
    expect(panel).toHaveTextContent("The page does not say: Everyone uses it.");
    expect(panel).not.toHaveTextContent("First version");
  });

  it("shows the quoted words on a citation and sorts the pages by their use", () => {
    render(<ResultsView result={result()} jobId="a" ephemeral={false} />);
    const report = screen.getByRole("article", { name: "Report" });
    expect(within(report).getByRole("link", { name: "[1]" })).toHaveAttribute("title", "“The default is 40.”");

    fireEvent.click(screen.getByRole("tab", { name: "Sources (3)" }));
    expect(screen.getByRole("region", { name: "Cited in the report" })).toHaveTextContent("Documentation");
    expect(screen.getByRole("region", { name: "Read, but not cited" })).toHaveTextContent("A post");
    expect(screen.getByRole("region", { name: "Could not be read" })).toHaveTextContent("HTTP 403");
  });

  it("says when statements could not be checked", () => {
    render(<CheckSummary checked={[statement({}), statement({ outcome: "unchecked" })]} onInspect={() => undefined} />);
    expect(screen.getByTestId("check-summary")).toHaveTextContent("1 of 2 statements");
    expect(screen.getByTestId("check-summary")).toHaveTextContent("1 statement could not be checked and is marked in the text");
  });
});

describe("a report made before version 3", () => {
  it("keeps the check of its links and promises nothing about its statements", () => {
    const old = result({ evidence: null, research_notes: "Old notes", report_markdown: `[docs](${PAGE})` });
    render(<ResultsView result={old} jobId="a" ephemeral={false} />);
    expect(screen.getByTestId("citation-panel")).toBeInTheDocument();
    expect(screen.queryByTestId("check-summary")).not.toBeInTheDocument();
    expect(screen.getAllByRole("tab").map((tab) => tab.textContent)).toEqual([
      "Report",
      "Sources (1)",
      "Research notes",
      "Methodology",
    ]);
  });
});
