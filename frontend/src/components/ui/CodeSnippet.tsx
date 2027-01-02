import { CopyButton } from "./CopyButton";

/** A shell snippet with a copy button (no highlighting needed for commands). */
export function CodeSnippet({ code, label = "shell" }: { code: string; label?: string }) {
  return (
    <div className="overflow-hidden rounded-[3px] border border-line">
      <div className="flex items-center justify-between border-b border-line bg-surface-muted px-3 py-1">
        <span className="font-mono text-xs text-fg-subtle">{label}</span>
        <CopyButton text={code} />
      </div>
      {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a long line scrolls with the arrow keys */}
      <pre tabIndex={0} className="overflow-x-auto bg-code-bg px-4 py-3 font-mono text-sm leading-6 text-code-fg">
        <code>{code}</code>
      </pre>
    </div>
  );
}
