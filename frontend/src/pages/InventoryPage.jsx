import { Fragment, useState } from "react";
import { Answer, Method } from "../components/Answer";
import ResultPage from "../components/ResultPage";
import { ErrorMessage } from "../components/States";
import { StatusPill, STATUS_LABELS, Tile } from "../components/Tile";
import { useDatasets } from "../hooks/useDatasets";
import { ApiError } from "../services/api";
import { formatNumber } from "../services/format";

export default function InventoryPage() {
  return (
    <ResultPage
      kind="inventory"
      title="Inventory"
      intro="Which products to reorder, and when. Reorder points come from your daily sales; stock levels come only from your file."
    >
      {(data, dataset) => <Inventory data={data} dataset={dataset} />}
    </ResultPage>
  );
}

const FILTERS = ["all", "critical", "warning", "ok", "unknown"];

export function Inventory({ data, dataset }) {
  const [filter, setFilter] = useState("all");
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(null);
  const counts = Object.fromEntries(FILTERS.map((f) => [f, f === "all" ? data.items.length : data.items.filter((i) => i.status === f).length]));
  const term = query.trim().toLowerCase();
  const visible = data.items.filter((i) => {
    if (filter !== "all" && i.status !== filter) return false;
    if (!term) return true;
    return (
      i.product.toLowerCase().includes(term) ||
      i.sku.toLowerCase().includes(term) ||
      i.category.toLowerCase().includes(term)
    );
  });

  const urgent = counts.critical > 0 ? "critical" : counts.warning > 0 ? "warning" : null;

  return (
    <>
      {data.stock_data_available && (
        <Answer
          headline={counts.critical > 0
            ? `Reorder ${counts.critical === 1 ? "1 product" : `${formatNumber(counts.critical)} products`} now`
            : counts.warning > 0
              ? `Order ${counts.warning === 1 ? "1 product" : `${formatNumber(counts.warning)} products`} soon`
              : "Every product has enough stock for now"}
        >
          {urgent
            ? <>Use the <strong>{STATUS_LABELS[urgent]}</strong> filter below to see the list with a suggested order quantity for each.</>
            : "All stock levels in your file are above their reorder points. Check again after your next upload."}
        </Answer>
      )}

      <div className="tiles">
        <Tile label="Products" value={formatNumber(data.items.length)} />
        <Tile label="Reorder now" value={data.stock_data_available ? formatNumber(counts.critical) : "Unknown"}
          note={data.stock_data_available ? "Stock below reorder point" : "No stock column in file"} />
        <Tile label="Order soon" value={data.stock_data_available ? formatNumber(counts.warning) : "Unknown"}
          note={data.stock_data_available ? "Within 30% of reorder point" : "No stock column in file"} />
      </div>

      {!data.stock_data_available && (
        <div className="alert alert-info">
          <strong>Your file has no stock levels, so I-ODSS cannot tell what needs restocking.</strong>
          <p className="small" style={{ marginTop: "var(--space-xs)" }}>
            The reorder points below are still calculated from your sales. To get restock alerts, add a column such
            as <em>Stock</em> or <em>Stock on hand</em> with the quantity you had on each date, and upload again.
          </p>
        </div>
      )}

      <section className="card">
        <div className="card-header">
          <h2>Reorder points</h2>
          <span className="spacer" />
          <input
            type="search"
            className="input search-input"
            aria-label="Search products"
            placeholder="Search product or SKU…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <div className="pill-filters" role="group" aria-label="Filter by status">
            {FILTERS.filter((f) => f === "all" || counts[f] > 0).map((f) => (
              <button key={f} type="button" aria-pressed={filter === f} onClick={() => setFilter(f)}>
                {f === "all" ? "All" : STATUS_LABELS[f]} ({counts[f]})
              </button>
            ))}
          </div>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Product</th>
                <th>Status</th>
                <th className="num">Stock <span className="th-note">(your file)</span></th>
                <th className="num">Reorder point <span className="th-note">(calculated)</span></th>
                <th className="num">Sold per day</th>
                <th className="num">Lead time</th>
                <th className="num">Suggested order</th>
                <th className="num">Days left</th>
                <th><span className="visually-hidden">Details</span></th>
              </tr>
            </thead>
            <tbody>
              {visible.map((i) => (
                <Fragment key={i.sku}>
                  <tr className={open === i.sku ? "row-open" : undefined}>
                    <td>{i.product}<span className="cell-sub">{i.sku} · {i.category}</span></td>
                    <td><StatusPill status={i.status} /></td>
                    <td className="num">{i.stock === null ? "Not in file" : formatNumber(i.stock)}</td>
                    <td className="num">{formatNumber(i.rop, 1)}</td>
                    <td className="num">{formatNumber(i.velocity, 2)}</td>
                    <td className="num">{i.lead} days</td>
                    <td className="num">{i.reorder_qty === null ? "—" : formatNumber(i.reorder_qty)}</td>
                    <td className="num">{i.days_until_stockout === null ? "—" : formatNumber(i.days_until_stockout, 1)}</td>
                    <td>
                      <button className="link-button small" onClick={() => setOpen(open === i.sku ? null : i.sku)}
                        aria-expanded={open === i.sku}>
                        {open === i.sku ? "Hide" : "Why?"}
                      </button>
                    </td>
                  </tr>
                  {open === i.sku && (
                    <tr className="detail-row">
                      <td colSpan={9}>
                        <div className="stack" style={{ gap: "var(--space-sm)" }}>
                          <p>{i.plain_explain}</p>
                          <p className="small secondary">
                            Safety stock {formatNumber(i.safety_stock, 1)} units · {formatNumber(i.total_sold)} sold in total ·
                            average rating {i.avg_rating === null ? "not in file" : formatNumber(i.avg_rating, 1)} ·
                            return rate {i.return_rate === null ? "not in file" : `${formatNumber(i.return_rate, 1)}%`}
                          </p>
                          <details className="tech"><summary>Technical details</summary><p>{i.xai}</p></details>
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>

      </section>

      {dataset && (
        <LeadTimeEditor
          key={`${dataset.id}-${JSON.stringify(dataset.analysis_settings?.lead_times ?? {})}`}
          items={data.items}
          datasetId={dataset.id}
        />
      )}

      <Method hint="Reorder point = daily demand × lead time + safety stock">
        <p className="small secondary">
          Reorder point = daily sales × supplier lead time + safety stock. Lead times are typical defaults for each
          category, not your real supplier times. Stock levels and restock status come only from the stock column in
          your file; I-ODSS never estimates stock on hand. Open <strong>Why?</strong> on a product for its safety stock,
          ratings and returns.
        </p>
      </Method>
    </>
  );
}

function LeadTimeEditor({ items, datasetId }) {
  const ctx = useDatasets();
  const updateSettings = ctx?.updateSettings;
  const initial = {};
  for (const item of items) {
    if (!(item.category in initial)) initial[item.category] = String(item.lead);
  }
  const categories = Object.keys(initial).sort();
  const [draft, setDraft] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [saved, setSaved] = useState(false);

  if (!updateSettings || categories.length === 0) return null;

  const submit = async (e) => {
    e.preventDefault();
    const leadTimes = {};
    for (const cat of categories) {
      const days = Number(draft[cat]);
      if (!Number.isInteger(days) || days < 1 || days > 365) {
        setError(new ApiError(0, "client_check", `Lead time for ${cat} must be a whole number of days (1–365).`));
        return;
      }
      leadTimes[cat] = days;
    }
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      await updateSettings(datasetId, { lead_times: leadTimes });
      setSaved(true);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <details className="method no-print">
      <summary>
        <span>
          <span className="method-title">Adjust supplier lead times</span>
          <span className="method-hint">Override default category lead days and recalculate reorder points without re-uploading</span>
        </span>
      </summary>
      <form className="method-body stack" onSubmit={submit} noValidate>
        <div className="lead-grid">
          {categories.map((cat) => (
            <div key={cat} className="field">
              <label htmlFor={`lead-${cat}`}>{cat} (days)</label>
              <input
                id={`lead-${cat}`}
                className="input input-short"
                type="number"
                min="1"
                max="365"
                step="1"
                value={draft[cat]}
                onChange={(e) => {
                  setSaved(false);
                  setDraft((prev) => ({ ...prev, [cat]: e.target.value }));
                }}
              />
            </div>
          ))}
        </div>
        <ErrorMessage error={error} title="Could not update lead times" />
        <div className="row">
          <button className="btn btn-primary btn-small" type="submit" disabled={busy}>
            {busy ? "Recalculating…" : "Save & recalculate"}
          </button>
          {saved && <span className="small secondary">Reorder points updated.</span>}
        </div>
      </form>
    </details>
  );
}
