import { Link } from "react-router";
import { formatRelative } from "../../lib/format";
import type { ProjectOut } from "../../lib/types";
import { sheetClasses } from "../ui/styles";

const runsOf = (project: ProjectOut) =>
  project.runs === 0
    ? "No runs yet"
    : `${project.runs} ${project.runs === 1 ? "run" : "runs"}${project.active_runs > 0 ? `, ${project.active_runs} in progress` : ""}`;

export function ProjectList({ projects, now }: { projects: readonly ProjectOut[]; now: number }) {
  return (
    <ul aria-label="Projects" className={`${sheetClasses} divide-y divide-line`}>
      {projects.map((project) => (
        <li key={project.id} className="px-4 py-3.5 sm:px-5">
          <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-0.5">
            <Link
              to={`/projects/${project.id}`}
              className="min-w-0 font-semibold wrap-break-word underline decoration-transparent decoration-2 underline-offset-[3px] hover:decoration-accent-solid"
            >
              {project.name}
            </Link>
            <p className="text-sm text-fg-muted">
              {runsOf(project)}
              {project.last_run_at && (
                <>
                  , last <time dateTime={project.last_run_at}>{formatRelative(project.last_run_at, now)}</time>
                </>
              )}
            </p>
          </div>
          {project.objective && (
            <p className="mt-0.5 line-clamp-2 max-w-[75ch] text-sm leading-6 wrap-break-word text-fg-muted">
              {project.objective}
            </p>
          )}
        </li>
      ))}
    </ul>
  );
}
