import { useEffect, useRef, type RefObject } from "react";
import { useLocation } from "react-router";

/** A browser moves the focus to the top of a new document; a page change in the app has to do it. */
export function usePageFocus(): RefObject<HTMLElement | null> {
  const { pathname } = useLocation();
  const mainRef = useRef<HTMLElement>(null);
  const shownPath = useRef(pathname);

  useEffect(() => {
    if (shownPath.current === pathname) return;
    shownPath.current = pathname;
    mainRef.current?.focus({ preventScroll: true });
  }, [pathname]);

  return mainRef;
}
