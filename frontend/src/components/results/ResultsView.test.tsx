import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { EvidenceOut, JobOut, ResultOut, StatementOut } from "../../lib/types";
import { CheckSummary } from "./CheckSummary";
import ResultsView from "./ResultsView";

const JOB: Pick<JobOut, "id" | "topic" | "options"> = {
  id: "a",
  topic: "T",
  options: { depth: "standard", report_style: "technical_report", model: "m", instructions: null, team: null, plan: null },
};
const PAGE = "https://docs.example.org/guide";
const LINK = `${PAGE}#:~:text=The%20default%20is%2040.`;

function statement(overrides: Partial<StatementOut>): StatementOut {
  return { text: "The default is 40.", section: "Findings", outcome: "supported", findings: [1], before: "", problem: "", ...overrides };
}

const EVIDENCE: EvidenceOut = {
  questions: [{ text: "What is the default?", query: "default value", asked_by: "", gap: "Why it is 40" }],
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
    render(<ResultsView result={result()} job={JOB} ephemeral={false} agents={null} />);
    expect(screen.getByTestId("check-summary")).toHaveTextContent(
      "confirmed 1 of 1 statement against the pages they cite. Before that, 1 statement was corrected and 1 statement was removed.",
    );

    fireEvent.click(screen.getByRole("button", { name: "Statements and quotes" }));
    expect(screen.getByRole("tab", { name: "Evidence (2)" })).toHaveFocus();
    const panel = screen.getByRole("tabpanel", { name: "Evidence (2)" });
    expect(panel).toHaveTextContent("First version: “The default is 400.”");
    expect(panel).toHaveTextContent("Contradicted by the page: The default is 400.");
    expect(within(panel).getAllByRole("link", { name: /The guide/ })[0]).toHaveAttribute("href", LINK);
    expect(panel).toHaveTextContent("Not answered by the pages: Why it is 40");

    fireEvent.click(within(panel).getByRole("button", { name: /^Removed/ }));
    expect(panel).toHaveTextContent("Not on the page: Everyone uses it.");
    expect(panel).not.toHaveTextContent("First version");
  });

  it("opens the evidence of a number and gives the focus back", () => {
    render(<ResultsView result={result()} job={JOB} ephemeral={false} agents={null} />);
    const number = screen.getByRole("button", { name: "Evidence from source 1" });
    expect(number).toHaveAttribute("title", "“The default is 40.”");
    fireEvent.click(number);
    expect(number).toHaveAttribute("aria-expanded", "true");
    const inspector = screen.getByRole("region", { name: "Evidence" });
    expect(within(inspector).getByRole("heading", { name: "Evidence" })).toHaveFocus();
    expect(inspector).toHaveTextContent("Corrected, then confirmed");
    expect(inspector).toHaveTextContent("What is the default?");
    expect(within(inspector).getByRole("link", { name: /The guide/ })).toHaveAttribute("href", LINK);

    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("region", { name: "Evidence" })).not.toBeInTheDocument();
    expect(number).toHaveFocus();
  });

  it("says what rests on little, what is a mere abstract and what an earlier run found", () => {
    const [guide, post] = EVIDENCE.sources;
    const paper = {
      title: "A paper", doi: "", authors: ["A. One", "B. Two", "C. Three", "D. Four"], groups: [],
      year: "2025", journal: "The Journal", volume: "", issue: "", pages: "",
    };
    const evidence: EvidenceOut = {
      questions: [
        { ...EVIDENCE.questions[0]!, asked_on: "2026-11-03" },
        { text: "What else?", query: "else", asked_by: "", gap: "" },
      ],
      sources: [
        { ...guide!, abstract: true, paper },
        { ...post!, number: 2, reused: true, accessed: "2026-11-03" },
      ],
      findings: [{ ...EVIDENCE.findings[0]!, question: 1, found_on: "2026-11-03" }],
      statements: [
        statement({ labels: ["single_source"], origins: ["docs.example.org"] }),
        statement({ text: "People like it.", labels: ["single_source", "forum_or_blog"], origins: ["blog.example.com"] }),
      ],
    };
    render(<ResultsView result={result({ evidence })} job={JOB} ephemeral={false} agents={null} />);
    fireEvent.click(screen.getByRole("tab", { name: "Evidence (2)" }));
    expect(screen.getByText("One source: docs.example.org")).toBeInTheDocument();
    expect(screen.getByText("Forum or blog only")).toBeInTheDocument();
    const panel = screen.getByRole("tabpanel", { name: "Evidence (2)" });
    expect(panel).toHaveTextContent(
      "In the summary and the key findings, 2 statements rest on one source, 1 only on forums or blogs.",
    );
    expect(panel).toHaveTextContent("asked in the earlier run of Nov 3, 2026");
    expect(panel).toHaveTextContent("0 findings from the search “else”, and 1 from earlier runs");

    fireEvent.click(screen.getByRole("tab", { name: "Sources (2)" }));
    const cited = screen.getByRole("region", { name: "Cited in the report" });
    expect(cited).toHaveTextContent("A. One; B. Two; C. Three and others. The Journal, 2025");
    expect(cited).toHaveTextContent("abstract only");
    expect(cited).toHaveTextContent("read by an earlier run on Nov 3, 2026");
  });

  it("sorts the pages by their use", () => {
    render(<ResultsView result={result()} job={JOB} ephemeral={false} agents={null} />);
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
    render(<ResultsView result={old} job={JOB} ephemeral={false} agents={null} />);
    expect(screen.getByTestId("citation-panel")).toBeInTheDocument();
    expect(screen.queryByTestId("check-summary")).not.toBeInTheDocument();
    expect(screen.getAllByRole("tab").map((tab) => tab.textContent)).toEqual([
      "Report",
      "Sources (1)",
      "Research notes",
      "Methodology",
      "Agents",
    ]);
  });
});
