import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../services/api";
import { useDatasets } from "./useDatasets";

/**
 * Loads one saved analysis ("dashboard", "forecast", ...) for the dataset
 * chosen in the top bar, and reloads when the user picks another dataset.
 * Cached results render immediately without duplicate API calls; answers that
 * arrive after the user switched datasets are ignored.
 */
export function useResult(kind) {
  const { current, getCachedResult, loadResult, cacheVersion = 0 } = useDatasets();
  const datasetId = current?.id ?? null;
  const cached = datasetId && getCachedResult ? getCachedResult(datasetId, kind) : undefined;
  const [state, setState] = useState(() =>
    cached !== undefined
      ? { status: "ready", data: cached, error: null }
      : { status: "idle", data: null, error: null },
  );
  const latest = useRef(0);

  const load = useCallback(async (force = false) => {
    if (!datasetId) return;
    const hit = !force && getCachedResult ? getCachedResult(datasetId, kind) : undefined;
    if (hit !== undefined) {
      setState({ status: "ready", data: hit, error: null });
      return;
    }
    const request = ++latest.current;
    setState((s) => ({ ...s, status: "loading", error: null }));
    try {
      const data = loadResult
        ? await loadResult(datasetId, kind, { force })
        : await api.getResult(datasetId, kind);
      if (request === latest.current) setState({ status: "ready", data, error: null });
    } catch (error) {
      if (request === latest.current) setState({ status: "error", data: null, error });
    }
  }, [datasetId, kind, getCachedResult, loadResult]);

  useEffect(() => {
    if (datasetId) load(false);
    else setState({ status: "idle", data: null, error: null });
  }, [datasetId, load, cacheVersion]);

  const reload = useCallback(() => load(true), [load]);

  return { ...state, reload };
}
