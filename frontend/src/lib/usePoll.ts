import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Fetch now and then every `ms` while the tab is visible. Keeps the last good
 * data when a refresh fails, so the screen does not flash empty.
 */
export function usePoll<T>(fetcher: () => Promise<T>, ms = 5000) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);
  const fetchRef = useRef(fetcher);
  fetchRef.current = fetcher;

  const refresh = useCallback(async () => {
    try {
      const d = await fetchRef.current();
      setData(d);
      setError(null);
      setUpdatedAt(new Date());
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let timer: ReturnType<typeof setInterval> | undefined;
    const start = () => {
      void refresh();
      timer = setInterval(() => document.visibilityState === "visible" && void refresh(), ms);
    };
    start();
    return () => clearInterval(timer);
  }, [refresh, ms]);

  return { data, error, loading, updatedAt, refresh };
}
