/**
 * What a visitor is writing: the team, the plan and the request, as text fields hold them.
 * The limits are those of the API (`web/team_schemas.py`), which checks everything again.
 */
import type {
  CodeChoice,
  Depth,
  JobOut,
  OwnResearcher,
  Plan,
  ProjectOut,
  ReportStyle,
  ResearchCreate,
  Team,
} from "./types";

export const NOTE_MAX = 500;
export const MAX_OWN_RESEARCHERS = 3;
export const NAME_MAX = 60;
export const FOCUS_MAX = 300;
export const ONLY_SITES_MAX = 10;
export const BLOCKED_SITES_MAX = 20;
export const QUESTION_MAX = 300;
export const QUERY_MAX = 200;

/** A `Team` whose sites are still text, one on each line. */
export interface TeamDraft extends Omit<Team, "only_sites" | "blocked_sites"> {
  only_sites: string;
  blocked_sites: string;
}

export const STANDARD_TEAM: Team = {
  planner_note: "",
  researcher_note: "",
  writer_note: "",
  researchers: [],
  code: "auto",
  only_sites: [],
  blocked_sites: [],
  memory: false,
};

export const toTeamDraft = (team: Team): TeamDraft => ({
  ...team,
  only_sites: team.only_sites.join("\n"),
  blocked_sites: team.blocked_sites.join("\n"),
});

/** Sites as people paste them: one on a line, or with commas and spaces between them. */
const sites = (text: string) => text.split(/[\s,;]+/).filter(Boolean);

export const toTeam = (draft: TeamDraft): Team => ({
  planner_note: draft.planner_note.trim(),
  researcher_note: draft.researcher_note.trim(),
  writer_note: draft.writer_note.trim(),
  researchers: draft.researchers.map(({ name, focus }) => ({ name: name.trim(), focus: focus.trim() })),
  code: draft.code,
  only_sites: sites(draft.only_sites),
  blocked_sites: sites(draft.blocked_sites),
  memory: draft.memory ?? false,
});

const SITE = /^(?:[a-z][a-z0-9+.-]*:\/\/)?(?:[^\s/:.]+\.)+[^\s/:.\d][^\s/:.]*(?::\d+)?(?:\/.*)?$/i;

export interface TeamErrors {
  planner_note?: string;
  researcher_note?: string;
  writer_note?: string;
  only_sites?: string;
  blocked_sites?: string;
  /** By position in `researchers`. */
  researchers: { name?: string; focus?: string }[];
}

const tooLong = (text: string, max: number) =>
  text.trim().length > max ? `Keep it under ${max} characters.` : undefined;

function siteError(text: string, max: number): string | undefined {
  const all = sites(text);
  const wrong = all.find((site) => !SITE.test(site));
  if (wrong) return `“${wrong.slice(0, 60)}” is not the address of a site, like example.org.`;
  return all.length > max ? `Name at most ${max} sites.` : undefined;
}

function researcherErrors(one: OwnResearcher, others: OwnResearcher[]): TeamErrors["researchers"][number] {
  const name = one.name.trim();
  const focus = one.focus.trim();
  const taken = others.some((other) => other.name.trim().toLowerCase() === name.toLowerCase());
  return {
    name: !name ? "Give it a name." : taken ? "Another Researcher has this name." : tooLong(name, NAME_MAX),
    focus: focus.length < 3 ? "Say what it looks for." : tooLong(focus, FOCUS_MAX),
  };
}

export function teamErrors(draft: TeamDraft): TeamErrors {
  return {
    planner_note: tooLong(draft.planner_note, NOTE_MAX),
    researcher_note: tooLong(draft.researcher_note, NOTE_MAX),
    writer_note: tooLong(draft.writer_note, NOTE_MAX),
    only_sites: siteError(draft.only_sites, ONLY_SITES_MAX),
    blocked_sites: siteError(draft.blocked_sites, BLOCKED_SITES_MAX),
    researchers: draft.researchers.map((one, index) =>
      researcherErrors(one, draft.researchers.filter((_, other) => other !== index)),
    ),
  };
}

export function hasTeamErrors({ researchers, ...fields }: TeamErrors): boolean {
  return Object.values(fields).some(Boolean) || researchers.some((one) => Boolean(one.name ?? one.focus));
}

const CODE_DIFFERENCE: Record<CodeChoice, string | null> = {
  auto: null,
  always: "always a code example",
  never: "no code example",
};

const count = (number: number, one: string, many: string) => `${number} ${number === 1 ? one : many}`;

/** What sets a team apart from the standard one, in a few words each. */
export function teamDifferences(team: Team): string[] {
  const noted = [
    team.planner_note && "Planner",
    team.researcher_note && "Researcher",
    team.writer_note && "Writer",
  ].filter(Boolean);
  return [
    team.researchers.length > 0 ? count(team.researchers.length, "own Researcher", "own Researchers") : null,
    noted.length > 0 ? `a note for the ${noted.join(", ").replace(/, ([^,]*)$/, " and the $1")}` : null,
    CODE_DIFFERENCE[team.code],
    team.only_sites.length > 0 ? `only ${count(team.only_sites.length, "site", "sites")}` : null,
    team.blocked_sites.length > 0 ? `${count(team.blocked_sites.length, "site", "sites")} left out` : null,
    team.memory ? "findings of earlier runs" : null,
  ].filter((text): text is string => text !== null);
}

// --------------------------------------------------------------------------
// The plan
// --------------------------------------------------------------------------
/** The plan as it is sent. A question whose Researcher is gone goes to the standard one. */
export const cleanPlan = (plan: Plan, researchers: readonly OwnResearcher[]): Plan => ({
  code: plan.code,
  papers: plan.papers,
  questions: plan.questions.map(({ text, query, asked_by }) => ({
    text: text.trim(),
    // Without a search of its own, a question is searched as it stands.
    query: (query.trim() || text.trim()).slice(0, QUERY_MAX),
    asked_by: researchers.some((one) => one.name === asked_by) ? asked_by : "",
  })),
});

/** What is wrong with each question; undefined where nothing is. */
export function planErrors(plan: Plan): ({ text?: string; query?: string } | undefined)[] {
  return plan.questions.map(({ text, query }) => {
    const wrong = {
      text: text.trim().length < 3 ? "Write the question, or remove it." : tooLong(text, QUESTION_MAX),
      query: query.trim().length === 1 ? "Use at least 2 characters." : tooLong(query, QUERY_MAX),
    };
    return wrong.text || wrong.query ? wrong : undefined;
  });
}

// --------------------------------------------------------------------------
// The request
// --------------------------------------------------------------------------
export interface ResearchDraft {
  topic: string;
  instructions: string;
  depth: Depth;
  style: ReportStyle;
  /** Null for the default of the server. */
  model: string | null;
  projectId: string | null;
  /** Null for the saved team. */
  team: TeamDraft | null;
  /** Null if the Planner makes the plan when the run starts. */
  plan: Plan | null;
  /** The topic that the plan was made for. */
  plannedFor: string;
  /** The finished run whose findings are kept; the plan then has the further questions. */
  continues: { id: string; topic: string } | null;
}

export const EMPTY_DRAFT: ResearchDraft = {
  topic: "",
  instructions: "",
  depth: "standard",
  style: "technical_report",
  model: null,
  projectId: null,
  team: null,
  plan: null,
  plannedFor: "",
  continues: null,
};

export const NO_QUESTION = { text: "", query: "", asked_by: "" };

/** A new request in a project starts with the settings of the project. */
export const inProject = (draft: ResearchDraft, project: ProjectOut): ResearchDraft => ({
  ...draft,
  instructions: project.instructions ?? "",
  depth: project.depth,
  style: project.report_style,
  model: project.model,
  projectId: project.id,
});

/**
 * The request that a run was started with. If the run that it continued is gone, its further
 * questions alone would not cover the topic, so the Planner makes a new plan.
 */
export function requestOf({ topic, options, continues }: JobOut, projectId: string | null): ResearchCreate {
  const earlier = continues?.id ?? null;
  return {
    topic,
    ...options,
    plan: continues && !earlier ? null : options.plan,
    project_id: projectId,
    ...(earlier ? { continues: earlier } : {}),
  };
}

/** The same request once more, to be changed before it starts. */
export function fromRun(job: JobOut, projectId: string | null): ResearchDraft {
  const { plan = null, continues } = requestOf(job, projectId);
  return {
    topic: job.topic,
    instructions: job.options.instructions ?? "",
    depth: job.options.depth,
    style: job.options.report_style,
    model: job.options.model,
    projectId,
    team: toTeamDraft(job.options.team ?? STANDARD_TEAM),
    plan,
    plannedFor: plan ? job.topic : "",
    continues: continues && job.continues ? { id: continues, topic: job.continues.topic } : null,
  };
}

/** A new run that keeps what this one found and asks further questions. */
export const continuing = (job: JobOut, projectId: string | null): ResearchDraft => ({
  ...fromRun(job, projectId),
  plan: { questions: [NO_QUESTION], code: false },
  plannedFor: job.topic,
  continues: { id: job.id, topic: job.topic },
});

const STORED_AS = "mart:new-research:v1";

/** Keeps what is being written for this tab, so that a reload does not lose it. */
export const draftStore = {
  /** The draft of the form that was opened at `source`, if it is the one that was left. */
  load(source: string): ResearchDraft | null {
    try {
      const stored = JSON.parse(window.sessionStorage.getItem(STORED_AS) ?? "null") as unknown;
      if (typeof stored !== "object" || stored === null) return null;
      const { source: from, draft } = stored as { source?: unknown; draft?: unknown };
      return from === source && typeof draft === "object" && draft !== null
        ? { ...EMPTY_DRAFT, ...(draft as Partial<ResearchDraft>) }
        : null;
    } catch {
      return null;
    }
  },
  save(source: string, draft: ResearchDraft): void {
    try {
      window.sessionStorage.setItem(STORED_AS, JSON.stringify({ source, draft }));
    } catch {
      // No storage: the draft lasts as long as the page.
    }
  },
  clear(): void {
    try {
      window.sessionStorage.removeItem(STORED_AS);
    } catch {
      // Nothing was stored.
    }
  },
};
