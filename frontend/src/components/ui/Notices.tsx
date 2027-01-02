import { CircleCheck } from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { NoticeContext } from "./noticeContext";

const SHOWN_MS = 5000;

/** Shows the latest confirmation at the bottom of the screen and reads it out. */
export function Notices({ children }: { children: ReactNode }) {
  const [notice, setNotice] = useState<{ text: string; id: number } | null>(null);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), SHOWN_MS);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const notify = useCallback(
    (text: string) => setNotice((current) => ({ text, id: (current?.id ?? 0) + 1 })),
    [],
  );

  return (
    <NoticeContext.Provider value={notify}>
      {children}
      <div
        role="status"
        className="pointer-events-none fixed inset-x-4 bottom-4 z-50 flex justify-center print:hidden"
      >
        {notice && (
          <p
            key={notice.id}
            className="pointer-events-auto flex items-center gap-2 rounded-md bg-fg px-4 py-2.5 text-sm font-medium text-page"
          >
            <CircleCheck aria-hidden="true" className="size-4 shrink-0" />
            {notice.text}
          </p>
        )}
      </div>
    </NoticeContext.Provider>
  );
}
