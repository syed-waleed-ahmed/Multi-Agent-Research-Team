import { Trash } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { NavLink } from "react-router";
import { useHistory } from "../../hooks/useHistory";
import { useNow } from "../../hooks/useNow";
import { cn } from "../../lib/cn";
import { formatDateTime, formatRelative } from "../../lib/format";
import { historyStore, type HistoryEntry } from "../../lib/history";
import { Button } from "../ui/Button";
import { sheetClasses } from "../ui/styles";

/** "Your recent research": jobs started in this browser (stored locally). */
export function HistoryList() {
  const entries = useHistory();
  const now = useNow(60_000);
  const persistent = historyStore.isPersistent();
  const [removed, setRemoved] = useState<{ entry: HistoryEntry; index: number } | null>(null);
  const undoRef = useRef<HTMLButtonElement>(null);
  // Removing a run also discards the token that can cancel it, so it can be taken back.
  const undoable = removed && !entries.some((entry) => entry.id === removed.entry.id) ? removed : null;

  // The button that had the focus is gone with its entry.
  useEffect(() => {
    if (removed) undoRef.current?.focus();
  }, [removed]);

  return (
    <section aria-labelledby="history-heading" className={cn(sheetClasses, "p-5")}>
      <h2 id="history-heading" className="text-sm font-semibold">
        Your recent research
        {entries.length > 0 && <span className="font-normal text-fg-subtle tabular-nums"> ({entries.length})</span>}
      </h2>

      {undoable && (
        <div className="mt-3 flex items-center justify-between gap-3 border-y border-line py-2 text-sm">
          <p role="status" className="line-clamp-2 min-w-0 wrap-break-word text-fg-muted">
            Removed “{undoable.entry.topic}”
          </p>
          <Button
            ref={undoRef}
            variant="secondary"
            size="sm"
            onClick={() => {
              historyStore.restore(undoable.entry, undoable.index);
              setRemoved(null);
            }}
          >
            Undo
          </Button>
        </div>
      )}

      {entries.length === 0 ? (
        <p className="mt-2 text-sm leading-6 text-fg-muted">
          Research you start in this browser appears here, so you can reopen it later.
        </p>
      ) : (
        <ul className="-mx-2 mt-2 space-y-0.5">
          {entries.map((entry, index) => (
            <li key={entry.id} className="flex items-start gap-1">
              <NavLink
                to={`/research/${entry.id}`}
                className={({ isActive }) =>
                  cn(
                    "min-w-0 flex-1 rounded-[3px] border-l-[3px] px-2 py-2 transition-colors",
                    isActive ? "border-accent-solid bg-accent-soft" : "border-transparent hover:bg-surface-muted",
                  )
                }
              >
                {({ isActive }) => (
                  <>
                    <span
                      className={cn(
                        "line-clamp-2 text-sm font-medium wrap-break-word",
                        isActive ? "text-accent-soft-fg" : "text-fg",
                      )}
                    >
                      {entry.topic}
                    </span>
                    <span className="mt-0.5 block text-xs text-fg-subtle" title={formatDateTime(entry.created_at)}>
                      <time dateTime={entry.created_at}>{formatRelative(entry.created_at, now)}</time>
                    </span>
                  </>
                )}
              </NavLink>
              <button
                type="button"
                onClick={() => {
                  setRemoved({ entry, index });
                  historyStore.remove(entry.id);
                }}
                aria-label={`Remove “${entry.topic}” from your history`}
                title="Remove from history"
                className="mt-1 inline-flex size-8 shrink-0 items-center justify-center rounded-[3px] text-fg-subtle transition-colors hover:bg-surface-muted hover:text-danger"
              >
                <Trash aria-hidden="true" className="size-4" />
              </button>
            </li>
          ))}
        </ul>
      )}

      {!persistent && (
        <p className="mt-3 text-sm leading-6 text-fg-subtle">
          Browser storage is unavailable, so this list only lasts until you close the tab.
        </p>
      )}
    </section>
  );
}
