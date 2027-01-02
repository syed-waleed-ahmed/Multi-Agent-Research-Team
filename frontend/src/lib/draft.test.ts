import { beforeEach, describe, expect, it } from "vitest";
import {
  EMPTY_DRAFT,
  STANDARD_TEAM,
  cleanPlan,
  draftStore,
  hasTeamErrors,
  planErrors,
  teamDifferences,
  teamErrors,
  toTeam,
  toTeamDraft,
} from "./draft";
import type { Team } from "./types";

const TEAM: Team = {
  ...STANDARD_TEAM,
  writer_note: "Short sentences.",
  planner_note: "Ask about costs.",
  researchers: [{ name: "Skeptic", focus: "what critics say" }],
  code: "never",
  only_sites: ["who.int", "europa.eu"],
};

describe("the team", () => {
  it("survives the way through the form", () => {
    expect(toTeam(toTeamDraft(TEAM))).toEqual(TEAM);
    expect(toTeam({ ...toTeamDraft(TEAM), only_sites: " who.int, europa.eu\n\n" }).only_sites).toEqual(TEAM.only_sites);
  });

  it("is described by what differs from the standard one", () => {
    expect(teamDifferences(STANDARD_TEAM)).toEqual([]);
    expect(teamDifferences(TEAM)).toEqual([
      "1 own Researcher",
      "a note for the Planner and the Writer",
      "no code example",
      "only 2 sites",
    ]);
  });

  it("accepts addresses as people paste them and names the one that is none", () => {
    const wrong = (only_sites: string) => teamErrors({ ...toTeamDraft(STANDARD_TEAM), only_sites }).only_sites;
    expect(wrong("https://www.who.int/news\nexample.org:8080 müller.de")).toBeUndefined();
    expect(wrong("who.int\nlocalhost")).toContain("localhost");
    expect(wrong("192.168.0.1")).toContain("192.168.0.1");
    expect(wrong(Array.from({ length: 11 }, (_, index) => `site${index}.org`).join("\n"))).toContain("at most 10");
  });

  it("finds a Researcher without a name, without a focus, or with a name twice", () => {
    const errors = teamErrors({
      ...toTeamDraft(STANDARD_TEAM),
      researchers: [
        { name: "Skeptic", focus: "risks" },
        { name: " skeptic ", focus: "" },
        { name: "", focus: "costs" },
      ],
    });
    expect(errors.researchers[1]?.name).toBe("Another Researcher has this name.");
    expect(errors.researchers[1]?.focus).toBe("Say what it looks for.");
    expect(errors.researchers[2]).toEqual({ name: "Give it a name.", focus: undefined });
    expect(hasTeamErrors(errors)).toBe(true);
    expect(hasTeamErrors(teamErrors(toTeamDraft(TEAM)))).toBe(false);
  });
});

describe("the plan", () => {
  it("searches a question as it stands, and gives the question of a removed Researcher to the standard one", () => {
    const plan = { code: false, questions: [{ text: " What is it? ", query: "", asked_by: "Gone" }] };
    expect(cleanPlan(plan, TEAM.researchers)).toEqual({
      code: false,
      questions: [{ text: "What is it?", query: "What is it?", asked_by: "" }],
    });
    expect(cleanPlan({ ...plan, papers: true }, []).papers).toBe(true);
  });

  it("names what is missing", () => {
    const question = { text: "What is it?", query: "it", asked_by: "" };
    const errors = planErrors({ code: false, questions: [question, { ...question, text: " " }] });
    expect(errors[0]).toBeUndefined();
    expect(errors[1]?.text).toBe("Write the question, or remove it.");
  });
});

describe("the draft of this tab", () => {
  beforeEach(() => window.sessionStorage.clear());

  it("comes back in the form that it was written in, and only there", () => {
    const draft = { ...EMPTY_DRAFT, topic: "Half a topic" };
    draftStore.save("?project=a", draft);
    expect(draftStore.load("?project=a")).toEqual(draft);
    expect(draftStore.load("")).toBeNull();
    draftStore.clear();
    expect(draftStore.load("?project=a")).toBeNull();
  });
});
