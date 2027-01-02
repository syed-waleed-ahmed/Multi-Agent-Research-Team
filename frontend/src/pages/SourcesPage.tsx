import { useCallback, useState } from "react";
import { useSearchParams } from "react-router";
import { useWorkspace } from "../components/shell/workspaceContext";
import { LibraryItem } from "../components/sources/LibraryItem";
import { Button } from "../components/ui/Button";
import { Empty } from "../components/ui/Empty";
import { Page } from "../components/ui/Page";
import { PageHeader } from "../components/ui/PageHeader";
import { Resourceful } from "../components/ui/Resourceful";
import { SearchField } from "../components/ui/SearchField";
import { Select } from "../components/ui/Select";
import { checkboxClasses, checkboxLabelClasses, sheetClasses } from "../components/ui/styles";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useNow } from "../hooks/useNow";
import { useResource } from "../hooks/useResource";
import { api } from "../lib/api";
import { cn } from "../lib/cn";
import { formatNumber } from "../lib/format";
import { sourceKindLabel } from "../lib/labels";
import type { SourceLibrary, SourceQuery } from "../lib/types";

const PAGE = 50;
/** The most that the server returns at once. */
const MOST_AT_ONCE = 100;

async function load(query: SourceQuery, count: number, signal: AbortSignal): Promise<SourceLibrary> {
  const first = await api.sources({ ...query, limit: Math.min(count, MOST_AT_ONCE) }, signal);
  while (first.sources.length < Math.min(count, first.total)) {
    const offset = first.sources.length;
    const next = await api.sources({ ...query, offset, limit: Math.min(count - offset, MOST_AT_ONCE) }, signal);
    if (next.sources.length === 0) break;
    first.sources.push(...next.sources);
  }
  return first;
}

/** Every page that the runs of the workspace have read. */
export default function SourcesPage() {
  useDocumentTitle("Sources");
  const now = useNow(60_000);
  const { projects } = useWorkspace();
  const [params, setParams] = useSearchParams();
  const search = params.toString();
  const [shown, setShown] = useState({ search, count: PAGE });
  const count = shown.search === search ? shown.count : PAGE;

  const sources = useResource(
    useCallback(
      (signal: AbortSignal) => {
        const wanted = new URLSearchParams(search);
        return load(
          {
            q: wanted.get("q") ?? "",
            kind: wanted.get("kind") ?? "",
            project: wanted.get("project") ?? "",
            cited: wanted.get("cited") === "true" || undefined,
            order: wanted.get("order") === "used" ? "used" : "recent",
          },
          count,
          signal,
        );
      },
      [search, count],
    ),
  );

  const filter = (name: string, value: string) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        if (value) next.set(name, value);
        else next.delete(name);
        return next;
      },
      { replace: true },
    );
  const kinds = Object.entries(sources.data?.kinds ?? {}).sort(([, a], [, b]) => b - a);
  const kind = params.get("kind") ?? "";

  return (
    <Page>
      <PageHeader title="Sources">
        The pages that your runs have read. A page that several runs used is listed once, with everything it was cited
        for.
      </PageHeader>
      <div className="space-y-4">
        <div className="grid grid-cols-2 items-center gap-3 sm:flex sm:flex-wrap">
          <SearchField
            label="Search titles and addresses"
            value={params.get("q") ?? ""}
            onChange={(value) => filter("q", value)}
            className="col-span-2 sm:min-w-56 sm:flex-1"
          />
          <Select
            aria-label="Kind of source"
            value={kind}
            onChange={(event) => filter("kind", event.target.value)}
            className="sm:w-48"
          >
            <option value="">Every kind</option>
            {kind && !kinds.some(([name]) => name === kind) && <option value={kind}>{sourceKindLabel(kind)}</option>}
            {kinds.map(([name, number]) => (
              <option key={name} value={name}>
                {sourceKindLabel(name)} ({number})
              </option>
            ))}
          </Select>
          {(projects.data?.length ?? 0) > 0 && (
            <Select
              aria-label="Project"
              value={params.get("project") ?? ""}
              onChange={(event) => filter("project", event.target.value)}
              className="sm:w-48"
            >
              <option value="">Every project</option>
              <option value="none">Without a project</option>
              {projects.data?.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
            </Select>
          )}
          <Select
            aria-label="Order"
            value={params.get("order") ?? ""}
            onChange={(event) => filter("order", event.target.value)}
            className="sm:w-44"
          >
            <option value="">Latest first</option>
            <option value="used">Most cited first</option>
          </Select>
          <label className={cn(checkboxLabelClasses, "sm:basis-full")}>
            <input
              type="checkbox"
              checked={params.get("cited") === "true"}
              onChange={(event) => filter("cited", event.target.checked ? "true" : "")}
              className={checkboxClasses}
            />
            Only cited pages
          </label>
        </div>

        <Resourceful resource={sources} name="sources">
          {({ sources: list, total }) =>
            list.length === 0 ? (
              search ? (
                <Empty
                  title="No page matches"
                  actions={
                    <Button variant="secondary" size="sm" onClick={() => setParams({}, { replace: true })}>
                      Show all pages
                    </Button>
                  }
                />
              ) : (
                <Empty title="No pages yet">Once a run is finished, the pages it read are collected here.</Empty>
              )
            ) : (
              <div className={sheetClasses}>
                <p role="status" className="border-b border-line px-4 py-3 text-sm font-medium tabular-nums sm:px-5">
                  {formatNumber(total)} {total === 1 ? "page" : "pages"}
                </p>
                <ul aria-label="Pages" className="divide-y divide-line">
                  {list.map((source) => (
                    <LibraryItem key={source.url} source={source} now={now} />
                  ))}
                </ul>
                {list.length < total && (
                  <div className="border-t border-line p-3 text-center">
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={sources.loading}
                      onClick={() => setShown({ search, count: count + PAGE })}
                    >
                      {sources.loading ? "Loading…" : `Show more (${list.length} of ${total})`}
                    </Button>
                  </div>
                )}
              </div>
            )
          }
        </Resourceful>
      </div>
    </Page>
  );
}
