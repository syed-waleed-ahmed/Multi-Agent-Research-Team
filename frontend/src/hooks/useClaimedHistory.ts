import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { historyStore } from "../lib/history";

/** The server takes this many at once. */
const MOST = 50;

/**
 * Move runs from before the workspace into it, once per visit. Returns false until that is
 * over, so that no screen shows a list without them.
 */
export function useClaimedHistory(): boolean {
  const [runs] = useState(() =>
    historyStore
      .getSnapshot()
      .flatMap(({ id, owner_token: token }) => (token ? [{ id, owner_token: token }] : []))
      .slice(0, MOST),
  );
  const [done, setDone] = useState(runs.length === 0);

  useEffect(() => {
    if (runs.length === 0) return;
    const controller = new AbortController();
    api
      .claim(runs, controller.signal)
      .then(({ claimed }) => {
        const tried = runs.map((run) => run.id);
        historyStore.settle(tried, claimed);
      })
      // The tokens stay where they are, and the next visit tries again.
      .catch(() => undefined)
      .finally(() => {
        if (!controller.signal.aborted) setDone(true);
      });
    return () => controller.abort();
  }, [runs]);

  return done;
}
