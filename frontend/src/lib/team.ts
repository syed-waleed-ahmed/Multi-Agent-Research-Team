/**
 * The team as the public pages describe it. These pages must be readable while the server
 * still wakes up, so they do not wait for `GET /meta`; a browser test compares the names.
 */
export interface TeamMember {
  name: string;
  /** What it hands over. */
  output: string;
  text: string;
  /** The rules it works by. */
  points: string[];
}

export const TEAM: readonly TeamMember[] = [
  {
    name: "Planner",
    output: "Questions and searches",
    text: "Splits the topic into a few questions, each with its own web search, and decides whether a code example would help.",
    points: [
      "Writes more questions the deeper you ask it to go.",
      "It sees your topic, your instructions and your settings for the team, and no web page.",
      "You can read its plan and change it before the run starts.",
    ],
  },
  {
    name: "Researcher",
    output: "Findings with quotes",
    text: "Reads the pages that search found and picks the sentences that answer each question.",
    points: [
      "Code runs the searches, opens the pages and numbers their sentences. The model answers with numbers, and code copies the words, so no quote is made up.",
      "Only pages that search returned are opened, never an address that a model wrote.",
      "What the pages do not answer is noted, and deeper runs search for it once more.",
      "You can add up to three Researchers of your own. Each one gets a question from its own side of the topic.",
    ],
  },
  {
    name: "Coder",
    output: "A code example, if it helps",
    text: "Works only on topics where the plan asks for it, and writes a short example from the findings.",
    points: ["The syntax of Python code is checked. The code is never run, and the report says so."],
  },
  {
    name: "Writer",
    output: "The first version of the report",
    text: "Writes the report from the findings alone and cites one for every statement.",
    points: [
      "It sees only the chosen sentences and never a whole page, which leaves hidden instructions on a page little room.",
      "It does not say what stayed open. That list comes from the Researcher's notes, so nothing is guessed.",
    ],
  },
  {
    name: "Fact-checker",
    output: "The checked report",
    text: "Compares every statement with the sentences it cites. What does not hold is corrected or removed.",
    points: [
      "It gets only the statement, the quotes it cites and the sentences around them.",
      "A statement that fails is rewritten once and checked again. If it fails again, it is removed.",
      "Without a verdict, a statement stays and is marked as not checked.",
    ],
  },
];
