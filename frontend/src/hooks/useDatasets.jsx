import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api } from "../services/api";

const DatasetContext = createContext(null);
const STORAGE_KEY = "iodss.currentDataset";

function readStoredId() {
  try {
    const value = Number(localStorage.getItem(STORAGE_KEY));
    return Number.isInteger(value) && value > 0 ? value : null;
  } catch {
    return null; // storage can be blocked (private window); just start fresh
  }
}

function storeId(id) {
  try {
    if (id) localStorage.setItem(STORAGE_KEY, String(id));
    else localStorage.removeItem(STORAGE_KEY);
  } catch {
    /* remembering the choice is only a convenience */
  }
}

/**
 * The logged-in user's uploaded datasets and which one is being viewed.
 * The chosen dataset id is remembered in this browser only.
 */
export function DatasetProvider({ children }) {
  const [datasets, setDatasets] = useState([]);
  const [currentId, setCurrentId] = useState(readStoredId);
  const [status, setStatus] = useState("loading"); // loading | ready | error
  const [error, setError] = useState(null);
  const [cacheVersion, setCacheVersion] = useState(0);
  const cacheRef = useRef(new Map());
  const inflightRef = useRef(new Map());

  const refresh = useCallback(async () => {
    setStatus((s) => (s === "ready" ? s : "loading"));
    try {
      const { datasets } = await api.listDatasets();
      setDatasets(datasets);
      setCurrentId((id) => {
        const next = datasets.some((d) => d.id === id) ? id : (datasets[0]?.id ?? null);
        storeId(next);
        return next;
      });
      setStatus("ready");
    } catch (err) {
      setError(err);
      setStatus("error");
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const select = (id) => {
    setCurrentId(id);
    storeId(id);
  };

  const added = (dataset) => {
    setDatasets((list) => [dataset, ...list]);
    select(dataset.id);
  };

  const remove = async (id) => {
    await api.deleteDataset(id);
    cacheRef.current.delete(id);
    setDatasets((list) => {
      const rest = list.filter((d) => d.id !== id);
      setCurrentId((curr) => {
        const next = curr === id ? (rest[0]?.id ?? null) : curr;
        storeId(next);
        return next;
      });
      return rest;
    });
  };

  const getCachedResult = useCallback((datasetId, kind) => {
    return cacheRef.current.get(datasetId)?.[kind];
  }, []);

  const loadResult = useCallback((datasetId, kind, { force = false } = {}) => {
    const cached = cacheRef.current.get(datasetId)?.[kind];
    if (!force && cached !== undefined) {
      return Promise.resolve(cached);
    }
    const key = `${datasetId}:${kind}`;
    if (!force && inflightRef.current.has(key)) {
      return inflightRef.current.get(key);
    }
    const promise = api.getResult(datasetId, kind).then((data) => {
      const existing = cacheRef.current.get(datasetId) ?? {};
      cacheRef.current.set(datasetId, { ...existing, [kind]: data });
      return data;
    }).finally(() => {
      inflightRef.current.delete(key);
    });
    inflightRef.current.set(key, promise);
    return promise;
  }, []);

  const updateSettings = useCallback(async (id, body) => {
    const res = await api.updateSettings(id, body);
    setDatasets((list) => list.map((d) => (d.id === id ? res.dataset : d)));
    const existing = cacheRef.current.get(id) ?? {};
    cacheRef.current.set(id, {
      ...existing,
      inventory: res.inventory,
      bundles: res.bundles,
      pricing: res.pricing,
      dashboard: res.dashboard,
    });
    setCacheVersion((v) => v + 1);
    return res;
  }, []);

  const current = datasets.find((d) => d.id === currentId) ?? null;

  return (
    <DatasetContext.Provider
      value={{
        datasets, current, status, error, refresh, select, added, remove,
        updateSettings, getCachedResult, loadResult, cacheVersion,
      }}
    >
      {children}
    </DatasetContext.Provider>
  );
}

export function useDatasets() {
  return useContext(DatasetContext);
}
