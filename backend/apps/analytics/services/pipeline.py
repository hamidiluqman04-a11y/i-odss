"""
Runs every analysis on one uploaded file in a single pass.

Called once per upload while the clean rows are still in memory. The
returned results contain only aggregated numbers and are what gets saved;
the rows themselves are discarded afterwards (privacy decision D1).
"""
import math

from .bundling import bundle_recommendations
from .forecasting import forecast_by_sku, forecast_demand
from .inventory import inventory_report
from .kpis import category_breakdown, dashboard_metrics, regional_breakdown, sku_summary, top_products, weekly_sales
from .pricing import DEFAULT_MARGIN, _sku_pricing_stats, pricing_analysis, promo_inputs


def json_safe(value):
    """
    Replace NaN and infinity with None everywhere in a result.
    PostgreSQL refuses to store them, and the browser cannot read them as JSON.
    """
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    return value


def run_analysis(rows, margin=DEFAULT_MARGIN, lead_times=None):
    """Returns {result kind: JSON-ready data} for every analysis."""
    skus = sku_summary(rows)
    inventory = inventory_report(rows, lead_times, skus=skus)
    top = top_products(rows, skus=skus)
    pricing_stats = _sku_pricing_stats(rows)
    forecast = forecast_demand(rows)
    if forecast.get("status") == "ok":
        forecast["by_sku"] = forecast_by_sku(rows, top)
    return json_safe({
        "dashboard": {
            "metrics":      dashboard_metrics(rows, inventory),
            "weekly_sales": weekly_sales(rows),
            "top_products": top,
            "categories":   category_breakdown(rows),
            "regions":      regional_breakdown(rows),
        },
        "inventory":    inventory,
        "forecast":     forecast,
        "bundles":      bundle_recommendations(rows, margin),
        "pricing":      pricing_analysis(rows, margin, _stats=pricing_stats),
        "promo_inputs": promo_inputs(rows, _stats=pricing_stats),
    })
