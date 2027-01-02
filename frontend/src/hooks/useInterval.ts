import { useEffect, useEffectEvent } from "react";

/** Call `tick` every `ms` while the tab is visible; `null` pauses it. */
export function useInterval(tick: () => void, ms: number | null): void {
  const onTick = useEffectEvent(tick);

  useEffect(() => {
    if (ms === null) return;
    const timer = window.setInterval(() => {
      if (!document.hidden) onTick();
    }, ms);
    return () => window.clearInterval(timer);
  }, [ms]);
}
