import { useEffect, useRef } from "react";

/**
 * Periodically invokes `onRefresh` without overlapping in-flight executions.
 * Pauses timers while the browser tab is hidden and syncs immediately when visible again.
 */
export function useAutoRefresh(
  onRefresh: () => Promise<void> | void,
  intervalMs: number,
  enabled = true
): void {
  const callbackRef = useRef(onRefresh);
  const inFlightRef = useRef(false);

  useEffect(() => {
    callbackRef.current = onRefresh;
  }, [onRefresh]);

  useEffect(() => {
    if (!enabled || intervalMs <= 0) {
      return;
    }

    let cancelled = false;
    let timerId: ReturnType<typeof setTimeout> | null = null;

    const clearTimer = () => {
      if (timerId !== null) {
        clearTimeout(timerId);
        timerId = null;
      }
    };

    const scheduleNext = () => {
      if (cancelled) return;
      clearTimer();
      timerId = setTimeout(() => {
        void runAndReschedule();
      }, intervalMs);
    };

    const runAndReschedule = async () => {
      if (cancelled) return;
      if (typeof document !== "undefined" && document.visibilityState === "hidden") {
        return;
      }
      if (!inFlightRef.current) {
        inFlightRef.current = true;
        try {
          await callbackRef.current();
        } catch {
          // Callers handle and surface request errors; keep background polling alive.
        } finally {
          inFlightRef.current = false;
        }
      }
      scheduleNext();
    };

    const handleVisibilityChange = () => {
      if (cancelled) return;
      if (document.visibilityState === "visible") {
        clearTimer();
        void runAndReschedule();
      } else {
        clearTimer();
      }
    };

    scheduleNext();
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", handleVisibilityChange);
    }

    return () => {
      cancelled = true;
      clearTimer();
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", handleVisibilityChange);
      }
    };
  }, [enabled, intervalMs]);
}
