import { X } from "lucide-react";
import { useSyncExternalStore } from "react";
import { Link } from "react-router";
import { useNow } from "../../hooks/useNow";
import { formatRelative } from "../../lib/format";
import { historyStore } from "../../lib/history";
import { buttonClasses } from "../ui/styles";

/**
 * Reports that this browser opened before it had a workspace and that belong to somebody
 * else's request. They cannot be moved into the workspace, so they stay listed here.
 */
export function EarlierRuns() {
  const entries = useSyncExternalStore(historyStore.subscribe, historyStore.getSnapshot, historyStore.getSnapshot);
  const now = useNow(60_000);
  if (entries.length === 0) return null;
  return (
    <section aria-labelledby="earlier-heading">
      <h2 id="earlier-heading" className="text-base font-bold">
        Opened earlier in this browser
      </h2>
      <p className="mt-1 max-w-[65ch] text-sm leading-6 text-fg-muted">
        These reports are not in your workspace. The server deletes them a few days after they were made.
      </p>
      <ul className="mt-3 divide-y divide-line border-y border-line">
        {entries.map((entry) => (
          <li key={entry.id} className="flex items-center gap-3 py-2 text-sm">
            <Link to={`/research/${entry.id}`} className="min-w-0 flex-1 truncate font-medium hover:underline">
              {entry.topic}
            </Link>
            <time dateTime={entry.created_at} className="shrink-0 text-fg-subtle">
              {formatRelative(entry.created_at, now)}
            </time>
            <button
              type="button"
              aria-label={`Remove “${entry.topic}” from this list`}
              onClick={() => historyStore.remove(entry.id)}
              className={buttonClasses("ghost", "icon", "size-8")}
            >
              <X aria-hidden="true" className="size-4" />
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
