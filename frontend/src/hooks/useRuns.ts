import { useCallback, useMemo, useState } from "react";
import { api } from "../lib/api";
import { isActive, type RunList, type RunQuery } from "../lib/types";
import { useInterval } from "./useInterval";
import { useResource, type Resource } from "./useResource";

const PAGE = 25;
/** The most runs that the server returns at once. */
const MOST_AT_ONCE = 100;
/** How often a list with a run at work is loaded again. */
const LIVE_MS = 5000;

export interface RunsState extends Resource<RunList> {
  /** Show the next page; null if there is none. */
  more: (() => void) | null;
}

/** The runs of the workspace that match `query`, kept up to date while one is at work. */
export function useRuns(query: Omit<RunQuery, "after" | "limit">, page = PAGE): RunsState {
  // The query is made anew on every render; its text only changes with its content.
  const text = JSON.stringify(query);
  const [shown, setShown] = useState({ text, count: page });
  const count = shown.text === text ? shown.count : page;

  const load = useCallback(
    async (signal: AbortSignal) => {
      const wanted = JSON.parse(text) as RunQuery;
      const list = await api.runs({ ...wanted, limit: Math.min(count, MOST_AT_ONCE) }, signal);
      while (list.next && list.runs.length < count) {
        const limit = Math.min(count - list.runs.length, MOST_AT_ONCE);
        const next = await api.runs({ ...wanted, limit, after: list.next }, signal);
        list.runs.push(...next.runs);
        list.next = next.next;
      }
      return list;
    },
    [text, count],
  );
  const resource = useResource(load);
  const { data, refresh } = resource;
  useInterval(refresh, data?.runs.some((run) => isActive(run.status)) ? LIVE_MS : null);

  const hasMore = data?.next != null;
  const more = useMemo(
    () => (hasMore ? () => setShown({ text, count: count + page }) : null),
    [hasMore, text, count, page],
  );
  return { ...resource, more };
}
