export function SkipLink() {
  return (
    <a
      href="#main"
      className="sr-only z-50 rounded-md border border-accent-line bg-accent-solid px-4 py-2 text-sm font-semibold text-accent-on focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
    >
      Skip to content
    </a>
  );
}
