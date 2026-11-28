"""
Pricing: price elasticity of demand (PED) and a promotion simulator.

Replaces the legacy /api/pricing and /api/simulate/promo (approved decision D2).

The legacy app did not measure elasticity. It took a fixed number per
category (e.g. Skincare = 0.75), nudged it by sales speed, and presented the
result as the product's PED, with a guaranteed-sounding revenue gain. Now:

  - PED is ESTIMATED from the seller's own data, per product, only when the
    price actually changed over time. Sales are grouped by week and a
    log-log regression is fitted:  ln(units) = a + PED × ln(price).
    PED = -1.5 means "a 1% higher price went with about 1.5% fewer units".
  - The estimate comes with a 95% range and a p-value. If the link between
    price and sales is not clear (p ≥ 0.05) no price advice is given.
  - Products whose price never changed get "insufficient price variation"
    and no PED at all. (The legacy category numbers have no stated source,
    so they are not shown.)
  - Advice is limited to a small (5%) price TEST, chosen by its estimated
    effect on PROFIT at an assumed margin, with revenue shown alongside.
  - The promo simulator uses correct profit maths: the legacy formula
    multiplied discounted revenue by (margin − discount), which is wrong.

Known limitation: price changes often happen together with promotions,
seasons or ads, so a regression on sales history shows association, not
proof of cause. The explanations say this.
"""
import math

import numpy as np
import statsmodels.api as sm

from .kpis import count_days

DEFAULT_MARGIN = 0.40          # legacy assumption: 40% gross margin
TEST_CHANGE = 0.05             # suggested price test: ±5%
MIN_WEEKS_WITH_SALES = 6
MIN_PRICE_RANGE = 0.03         # max and min weekly price must differ by ≥ 3% of the average
SIGNIFICANCE = 0.05


def _check_margin(margin):
    if not 0 < margin < 1:
        raise ValueError("Margin must be between 0 and 1 (e.g. 0.40 for 40%).")


def _weekly_price_and_units(rows, first_day, complete_weeks):
    """
    Per week (counted from the first date in the whole file): average price paid
    and units sold. An unfinished final week is left out, because its low unit
    count would look like a reaction to whatever the price was that week.
    """
    weeks = {}
    for r in rows:
        week = (r["date"] - first_day).days // 7
        if week >= complete_weeks:
            continue
        w = weeks.setdefault(week, [0.0, 0])
        w[0] += r["qty"] * r["price"]
        w[1] += r["qty"]
    return [(revenue / units, units) for _, (revenue, units) in sorted(weeks.items())]


def estimate_ped(weekly):
    """
    Fit ln(units) = a + b·ln(price) on (price, units) pairs.
    Returns (status, estimate dict or None).
    """
    if len(weekly) < MIN_WEEKS_WITH_SALES:
        return "insufficient_data", None
    prices = np.array([p for p, _ in weekly])
    units = np.array([u for _, u in weekly], dtype=float)
    if len(np.unique(np.round(prices, 2))) < 2 or (prices.max() - prices.min()) / prices.mean() < MIN_PRICE_RANGE:
        return "insufficient_price_variation", None

    fit = sm.OLS(np.log(units), sm.add_constant(np.log(prices))).fit()
    low, high = fit.conf_int(alpha=0.05)[1]
    # With perfectly flat sales some statistics are 0/0 (NaN): treat them as "no evidence".
    p_value = float(fit.pvalues[1]) if math.isfinite(fit.pvalues[1]) else 1.0
    ped = _rounded(fit.params[1], 2)
    if ped is None:
        return "insufficient_price_variation", None
    return "estimated", {
        "ped": ped,
        "ped_ci_low": _rounded(low, 2),
        "ped_ci_high": _rounded(high, 2),
        "p_value": round(p_value, 4),
        "r_squared": _rounded(fit.rsquared, 3),
        "reliability": "strong" if p_value < SIGNIFICANCE else "weak",
    }


def _rounded(value, digits):
    """Round a statistic, or None when it is not a real number (NaN / infinity)."""
    value = float(value)
    return round(value, digits) if math.isfinite(value) else None


CONSTANT_ELASTICITY_NOTE = (
    "Assumes buyers react to every price change the same way they did in your data (constant "
    "elasticity). The further a new price is from the prices you have actually charged, the less "
    "reliable this estimate becomes."
)


def project(weekly_units, price, ped, margin, change):
    """
    Estimated weekly revenue and profit if the price changes by `change`
    (e.g. -0.10 for 10% off), assuming the elasticity stays constant:
    units scale by (1 + change) ** PED for ANY size of change. That is a
    simplification — real buyers react differently to a 5% and a 50% change —
    so callers must label the result as an estimate (see CONSTANT_ELASTICITY_NOTE).
    Unit cost is taken as (1 - margin) × current price.
    """
    cost = (1 - margin) * price
    new_price = price * (1 + change)
    new_units = weekly_units * (1 + change) ** ped
    return {
        "weekly_units_now":    round(weekly_units, 2),
        "weekly_units_new":    round(new_units, 2),
        "weekly_revenue_now":  round(weekly_units * price, 2),
        "weekly_revenue_new":  round(new_units * new_price, 2),
        "weekly_profit_now":   round(weekly_units * (price - cost), 2),
        "weekly_profit_new":   round(new_units * (new_price - cost), 2),
    }


def _sku_groups(rows):
    groups = {}
    for r in rows:
        groups.setdefault(r["sku"], []).append(r)
    return groups


def _baseline(sku_rows, days):
    """Current price (latest sale date) and average units per calendar week."""
    latest = max(r["date"] for r in sku_rows)
    latest_rows = [r for r in sku_rows if r["date"] == latest]
    current_price = sum(r["qty"] * r["price"] for r in latest_rows) / sum(r["qty"] for r in latest_rows)
    weekly_units = sum(r["qty"] for r in sku_rows) / days * 7
    return current_price, weekly_units


def _explain(item, n_weeks):
    name = item["product"]
    status = item["status"]
    if status == "insufficient_data":
        return (
            f"'{name}' sold in only {n_weeks} different week(s). At least {MIN_WEEKS_WITH_SALES} are "
            f"needed to see how price affects its sales."
        )
    if status == "insufficient_price_variation":
        return (
            f"'{name}' was always sold at about the same price, so your data cannot show how buyers "
            f"react to a price change. Try a small, planned price test to collect this evidence."
        )
    ped, low, high = item["ped"], item["ped_ci_low"], item["ped_ci_high"]
    if item["reliability"] == "weak":
        spread = f", could be anywhere from {low} to {high}" if low is not None and high is not None else ""
        return (
            f"'{name}' was sold at different prices, but its sales did not move in a clear pattern with "
            f"price (PED {ped}{spread}). No price change is suggested."
        )
    if ped >= 0:
        return (
            f"For '{name}', sales were higher in weeks when the price was higher (PED {ped}). That is "
            f"unusual and probably caused by something else, such as a season or advertising, so no "
            f"price change is suggested."
        )
    text = (
        f"In weeks when '{name}' cost 1% more, about {abs(ped):.1f}% fewer units were sold "
        f"(PED {ped}, likely between {low} and {high}). "
        + ("Buyers are not very sensitive to price. " if ped > -1 else "Buyers are price-sensitive. ")
    )
    proj, change = item["projection"], item["test_change_pct"]
    if change:
        verb = "raising" if change > 0 else "lowering"
        text += (
            f"Based on this, {verb} the price by {abs(change):.0f}% to {item['test_price']:.2f} is estimated to "
            f"change weekly revenue from {proj['weekly_revenue_now']:.2f} to {proj['weekly_revenue_new']:.2f} "
            f"and weekly profit from {proj['weekly_profit_now']:.2f} to {proj['weekly_profit_new']:.2f} "
            f"(at a {item['margin_assumption'] * 100:.0f}% margin). "
        )
    else:
        text += "Neither a 5% increase nor a 5% decrease is estimated to raise profit, so keep the current price. "
    return text + "This is based on past sales and is not guaranteed — test the change and watch the results."


def _sku_pricing_stats(rows):
    """Per-SKU pricing metrics and PED regression, shared by pricing_analysis and promo_inputs."""
    first_day = min(r["date"] for r in rows)
    days = count_days(rows)
    stats = []
    for sku, sku_rows in _sku_groups(rows).items():
        weekly = _weekly_price_and_units(sku_rows, first_day, days // 7)
        status, est = estimate_ped(weekly)
        current_price, weekly_units = _baseline(sku_rows, days)
        prices = [r["price"] for r in sku_rows]
        stats.append({
            "sku": sku,
            "product": sku_rows[-1]["product"],
            "category": sku_rows[-1]["category"],
            "current_price": current_price,
            "price_min": min(prices),
            "price_max": max(prices),
            "weekly_units": weekly_units,
            "weekly": weekly,
            "status": status,
            "est": est,
        })
    return stats


def _apply_recommendation(item, weekly_units, current_price, margin):
    """Set recommendation, test_price, projection, assumption, and plain_explain on an item dict."""
    item["recommendation"] = "no_recommendation"
    item["test_change_pct"] = 0
    item["test_price"] = None
    item["projection"] = None
    item["assumption"] = None
    item["margin_assumption"] = margin
    if item["status"] == "estimated" and item["reliability"] == "strong" and item["ped"] is not None and item["ped"] < 0:
        options = {
            change: project(weekly_units, current_price, item["ped"], margin, change)
            for change in (TEST_CHANGE, -TEST_CHANGE)
        }
        best = max(options, key=lambda c: options[c]["weekly_profit_new"])
        if options[best]["weekly_profit_new"] > options[best]["weekly_profit_now"]:
            item["recommendation"] = "test_increase" if best > 0 else "test_decrease"
            item["test_change_pct"] = round(best * 100)
            item["test_price"] = round(current_price * (1 + best), 2)
            item["projection"] = options[best]
        else:
            item["recommendation"] = "hold"
            item["projection"] = project(weekly_units, current_price, item["ped"], margin, 0.0)
        item["assumption"] = CONSTANT_ELASTICITY_NOTE
    item["plain_explain"] = _explain(item, item["weeks_with_sales"])
    return item


def pricing_analysis(rows, margin=DEFAULT_MARGIN, _stats=None):
    """PED estimate and a cautious price-test suggestion for every product."""
    _check_margin(margin)
    stats = _stats if _stats is not None else _sku_pricing_stats(rows)
    items = []
    for s in stats:
        sku = s["sku"]
        weekly = s["weekly"]
        status, est = s["status"], s["est"]
        current_price, weekly_units = s["current_price"], s["weekly_units"]
        item = {
            "sku": sku,
            "product": s["product"],
            "category": s["category"],
            "current_price": round(current_price, 2),
            "price_min": round(s["price_min"], 2),
            "price_max": round(s["price_max"], 2),
            "weeks_with_sales": len(weekly),
            "status": status,
            "ped": None, "ped_ci_low": None, "ped_ci_high": None,
            "p_value": None, "r_squared": None, "reliability": None,
            "recommendation": "no_recommendation",
            "test_change_pct": 0, "test_price": None,
            "projection": None,
            "assumption": None,
            "margin_assumption": margin,
        }
        if est:
            item.update(est)
        _apply_recommendation(item, weekly_units, current_price, margin)
        item["xai"] = (
            f"Weekly log-log OLS over {len(weekly)} weeks: ln(units) = a + PED·ln(price). "
            + (f"PED={item['ped']} (95% CI {item['ped_ci_low']} to {item['ped_ci_high']}), "
               f"p={item['p_value']}, R²={item['r_squared']}." if est else f"Not estimated: {status}.")
        )
        items.append(item)

    order = {"test_increase": 0, "test_decrease": 0, "hold": 1, "no_recommendation": 2}
    items.sort(key=lambda i: (order[i["recommendation"]], i["sku"]))
    return {
        "items": items,
        "margin_assumption": margin,
        "estimated_count": sum(1 for i in items if i["status"] == "estimated"),
        "min_weeks_with_sales": MIN_WEEKS_WITH_SALES,
    }


def recalculate_pricing(saved_pricing, saved_promo_inputs, margin):
    """Recalculate price-test recommendations from saved pricing and promo_inputs at a new margin."""
    _check_margin(margin)
    items = []
    for saved in saved_pricing["items"]:
        item = dict(saved)
        inp = (saved_promo_inputs or {}).get(item["sku"], {})
        current_price = inp.get("current_price", item["current_price"])
        weekly_units = inp.get("weekly_units", 0.0)
        _apply_recommendation(item, weekly_units, current_price, margin)
        items.append(item)
    order = {"test_increase": 0, "test_decrease": 0, "hold": 1, "no_recommendation": 2}
    items.sort(key=lambda i: (order[i["recommendation"]], i["sku"]))
    return {**saved_pricing, "items": items, "margin_assumption": margin}


def promo_inputs(rows, _stats=None):
    """
    The per-product summary the promo simulator needs: current price, average
    weekly units and the PED estimate. Saving this (instead of the raw rows)
    lets promotions be simulated later without keeping the uploaded file.
    """
    stats = _stats if _stats is not None else _sku_pricing_stats(rows)
    inputs = {}
    for s in stats:
        est = s["est"]
        inputs[s["sku"]] = {
            "product": s["product"],
            "current_price": s["current_price"],
            "price_min": s["price_min"],   # lowest price ever charged
            "price_max": s["price_max"],
            "weekly_units": s["weekly_units"],
            "ped_status": s["status"],
            "ped": est["ped"] if est else None,
            "reliability": est["reliability"] if est else None,
        }
    return inputs


def simulate_promo(rows, sku, discount_pct, margin=DEFAULT_MARGIN):
    """Promo simulation straight from the clean rows (see simulate_promo_from)."""
    inputs = promo_inputs(rows).get(sku)
    if inputs is None:
        raise LookupError(f"SKU '{sku}' not found in the uploaded data.")
    return simulate_promo_from(sku, inputs, discount_pct, margin)


def simulate_promo_from(sku, inputs, discount_pct, margin=DEFAULT_MARGIN):
    """
    What a discount on one product would do to weekly revenue and profit.
    `inputs` is one product's entry from promo_inputs().
    The break-even volume increase is always exact; the projected volume
    change is only given when PED could be estimated reliably from the data.
    """
    _check_margin(margin)
    if isinstance(discount_pct, bool) or not isinstance(discount_pct, (int, float)) or not 1 <= discount_pct <= 80:
        raise ValueError("Discount must be a number between 1 and 80 (%).")

    d = discount_pct / 100
    current_price, weekly_units = inputs["current_price"], inputs["weekly_units"]
    ped, reliability, name = inputs["ped"], inputs["reliability"], inputs["product"]
    discounted_price = current_price * (1 - d)
    # Results saved before this field existed have no price range; treat as unknown.
    lowest_seen = inputs.get("price_min")
    beyond_data = lowest_seen is not None and discounted_price < lowest_seen * 0.995

    # Profit per unit falls from margin×p to (margin−d)×p, so units must rise by d/(margin−d).
    break_even = round(d / (margin - d) * 100, 1) if d < margin else None
    result = {
        "sku": sku, "product": name, "discount_pct": discount_pct,
        "original_price": round(current_price, 2),
        "discounted_price": round(discounted_price, 2),
        "lowest_price_seen": round(lowest_seen, 2) if lowest_seen is not None else None,
        "beyond_observed_prices": beyond_data,
        "margin_assumption": margin,
        "break_even_volume_increase_pct": break_even,
        "ped_status": inputs["ped_status"], "ped": ped, "reliability": reliability,
        "projection": None, "volume_change_pct": None, "is_profitable_estimate": None,
        "assumption": None,
    }

    if break_even is None:
        explain = (
            f"A {discount_pct}% discount is larger than your assumed {margin * 100:.0f}% margin, so every "
            f"unit of '{name}' would be sold at a loss, however many more you sell."
        )
    else:
        explain = (
            f"With a {margin * 100:.0f}% margin, a {discount_pct}% discount on '{name}' only pays off if "
            f"you sell at least {break_even:.0f}% more units than now. "
        )
        if reliability == "strong" and ped < 0:
            proj = project(weekly_units, current_price, ped, margin, -d)
            volume_change = round((proj["weekly_units_new"] / proj["weekly_units_now"] - 1) * 100, 1)
            profitable = proj["weekly_profit_new"] > proj["weekly_profit_now"]
            result.update(projection=proj, volume_change_pct=volume_change, is_profitable_estimate=profitable,
                          assumption=CONSTANT_ELASTICITY_NOTE)
            explain += (
                f"Your past sales (PED {ped}) suggest about {volume_change:.0f}% more units, so this "
                f"promotion is estimated to {'raise' if profitable else 'lower'} weekly profit "
                f"({proj['weekly_profit_now']:.2f} → {proj['weekly_profit_new']:.2f}). This is an estimate, "
                f"not a guarantee."
            )
            if beyond_data:
                explain += (
                    f" The discounted price ({discounted_price:.2f}) is lower than any price in your data "
                    f"({lowest_seen:.2f}), so this estimate goes beyond what your sales history can show."
                )
        else:
            explain += (
                "Your data does not show reliably how buyers of this product react to price, so I-ODSS "
                "cannot predict whether that will happen."
            )
    result["plain_explain"] = explain
    return result
