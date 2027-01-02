import { describe, expect, it } from "vitest";
import { indexStatements } from "./citations";
import type { EvidenceOut, StatementOut } from "./types";

const PAGE = "https://docs.example.org/guide";
const DEFAULT = `${PAGE}#:~:text=The%20default%20is%2040.`;
const LIMIT = `${PAGE}#:~:text=The%20limit%20is%20100.`;

const statement = (text: string, findings: number[], outcome: StatementOut["outcome"] = "supported"): StatementOut => ({
  text,
  section: "",
  outcome,
  findings,
  before: "",
  problem: "",
});

function indexOf(statements: StatementOut[]) {
  const quotes = (link: string) => [{ url: PAGE, text: "", link }];
  return indexStatements({
    questions: [],
    sources: [],
    findings: [
      { id: 1, question: 0, statement: "", quotes: quotes(DEFAULT) },
      { id: 2, question: 0, statement: "", quotes: quotes(LIMIT) },
    ],
    statements,
  } satisfies EvidenceOut);
}

describe("indexStatements", () => {
  it("takes the statement in front of the number when several cite the same words", () => {
    const index = indexOf([statement("It is 40 by default.", [1]), statement("Forty is the default.", [1])]);
    expect(index.find(DEFAULT, "It is **40** by default ")).toBe(0);
    expect(index.find(DEFAULT, "It is 40 by default. Forty is the default ")).toBe(1);
  });

  it("finds a statement by any of the quotes that one link holds", () => {
    const index = indexOf([statement("The limit is 100.", [2])]);
    expect(index.find(`${DEFAULT}&text=The%20limit%20is%20100.`, "The limit is 100 ")).toBe(0);
  });

  it("knows the cell of a table, which is listed with its row and column", () => {
    const index = indexOf([statement("Default, Value: 50", [1]), statement("Default, Value: 40", [1])]);
    expect(index.find(DEFAULT, "40 ")).toBe(1);
  });

  it("does not show a removed statement, and says when it knows none", () => {
    const index = indexOf([statement("It is 40.", [1], "removed")]);
    expect(index.find(DEFAULT, "It is 40 ")).toBe(-1);
    expect(index.find("https://elsewhere.example/", "It is 40 ")).toBe(-1);
  });
});
