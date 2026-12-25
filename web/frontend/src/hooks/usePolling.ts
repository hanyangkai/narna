import { useEffect, useRef } from "react";
import { RateLimitError } from "../api";

/** Run work on a timer. It stops while the tab is hidden and waits as long as the server asks after a 429. */
export function usePolling(work: () => Promise<unknown>, everyMs: number, enabled = true): void {
  const latest = useRef(work);
  latest.current = work;

  useEffect(() => {
    if (!enabled) return;
    let timer = 0;
    let stopped = false;
    const plan = (delay: number) => {
      window.clearTimeout(timer);
      if (!stopped && !document.hidden) timer = window.setTimeout(tick, delay);
    };
    const tick = () => {
      latest.current()
        .then(() => plan(everyMs))
        .catch((error: unknown) => plan(error instanceof RateLimitError ? Math.max(everyMs, error.retryAfterMs) : everyMs * 2));
    };
    const onVisible = () => {
      if (document.hidden) window.clearTimeout(timer);
      else plan(0);
    };
    plan(everyMs);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [everyMs, enabled]);
}
