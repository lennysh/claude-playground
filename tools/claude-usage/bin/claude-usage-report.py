#!/usr/bin/env python3
"""Report Claude Code usage from ~/claude-usage/usage.jsonl.

  claude-usage [daily|weekly|monthly|project|model|session|host] [options]

Options:
  --days N          only the last N days (default: all)
  --since DATE      YYYY-MM-DD (inclusive, local time)
  --until DATE      YYYY-MM-DD (inclusive, local time)
  --project TEXT    only rows whose working directory contains TEXT
  --model TEXT      only calls whose model name contains TEXT (e.g. opus)
  --by-model        break every row down by model (sub-rows under each row)
  --top N           show at most N rows (largest cost first for non-time groupings)
  --csv             CSV output instead of a table

Costs are ESTIMATES at the list prices in ~/claude-usage/pricing.json.
"""
import argparse
import csv
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone

USAGE_DIR = os.path.expanduser(os.environ.get("CLAUDE_USAGE_DIR", "~/claude-usage"))
LEDGER = os.path.join(USAGE_DIR, "usage.jsonl")
# pricing: $CLAUDE_USAGE_PRICING, else <usage dir>/pricing.json, else next to this script
PRICING = os.environ.get("CLAUDE_USAGE_PRICING") or next(
    (p for p in (os.path.join(USAGE_DIR, "pricing.json"),
                 os.path.join(os.path.dirname(os.path.realpath(__file__)), "pricing.json"))
     if os.path.exists(p)),
    os.path.join(USAGE_DIR, "pricing.json"))
HOME = os.path.expanduser("~")


def load_pricing():
    with open(PRICING) as f:
        p = json.load(f)
    # longest prefix first so claude-opus-5-5 beats claude-opus-5
    p["_order"] = sorted(p["models"], key=len, reverse=True)
    return p


def price_for(model, pricing):
    m = (model or "").split("@")[0]
    for key in pricing["_order"]:
        if m.startswith(key):
            return pricing["models"][key]
    return None


def cost(r, pricing, unknown):
    p = price_for(r.get("model"), pricing)
    if p is None:
        unknown[r.get("model")] += 1
        return 0.0
    w5 = r.get("cache_write_5m")
    w1 = r.get("cache_write_1h")
    if w5 is None and w1 is None:  # older records: assume 5m
        w5, w1 = r.get("cache_creation_input_tokens", 0), 0
    prompt = r["input_tokens"] + r["cache_read_input_tokens"] + w5 + w1
    lc = p.get("long_context")
    if lc and prompt > lc["threshold_tokens"]:
        p = {**p, **lc}
    usd = (r["input_tokens"] * p["input"]
           + r["output_tokens"] * p["output"]
           + r["cache_read_input_tokens"] * p["cache_read"]
           + w5 * p["input"] * pricing["cache_write_5m_mult"]
           + w1 * p["input"] * pricing["cache_write_1h_mult"]) / 1e6
    if r.get("speed") == "fast":
        usd *= pricing["fast_mult"]
    return usd


def local_dt(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()


def short_path(p):
    if not p:
        return "?"
    return "~" + p[len(HOME):] if p.startswith(HOME) else p


def key_for(r, by, dt):
    if by == "daily":
        return dt.strftime("%Y-%m-%d %a")
    if by == "weekly":
        monday = dt.date() - timedelta(days=dt.weekday())
        return f"week of {monday}"
    if by == "monthly":
        return dt.strftime("%Y-%m")
    if by == "project":
        return short_path(r.get("cwd"))
    if by == "model":
        return model_label(r)
    if by == "session":
        return r.get("session_id") or "?"
    if by == "host":
        return r.get("host") or "?"
    raise ValueError(by)


def model_label(r):
    return (r.get("model") or "?") + (" (fast)" if r.get("speed") == "fast" else "")


def human(n):
    for unit, div in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if abs(n) >= div:
            return f"{n / div:.1f}{unit}"
    return str(int(n))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("by", nargs="?", default="daily",
                    choices=["daily", "weekly", "monthly", "project", "model", "session", "host"])
    ap.add_argument("--days", type=int)
    ap.add_argument("--since")
    ap.add_argument("--until")
    ap.add_argument("--project")
    ap.add_argument("--model", help="only calls whose model name contains TEXT")
    ap.add_argument("--by-model", action="store_true", help="break every row down by model")
    ap.add_argument("--top", type=int)
    ap.add_argument("--csv", action="store_true")
    a = ap.parse_args()
    if a.by_model and a.by == "model":
        ap.error("--by-model is redundant with the 'model' view")

    if not os.path.exists(LEDGER):
        sys.exit(f"no ledger at {LEDGER}")
    pricing = load_pricing()

    tz = datetime.now().astimezone().tzinfo
    since = until = None
    if a.days:
        since = (datetime.now(tz) - timedelta(days=a.days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    if a.since:
        since = datetime.strptime(a.since, "%Y-%m-%d").replace(tzinfo=tz)
    if a.until:
        until = datetime.strptime(a.until, "%Y-%m-%d").replace(tzinfo=tz) + timedelta(days=1)

    cols = ["calls", "input", "output", "cache_write", "cache_read", "cost"]
    groups = defaultdict(lambda: dict.fromkeys(cols, 0))
    by_model = defaultdict(lambda: defaultdict(lambda: dict.fromkeys(cols, 0)))  # row -> model -> stats
    unknown = defaultdict(int)
    session_labels = {}
    first = last = None
    with open(LEDGER) as f:
        for line in f:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if not r.get("ts"):
                continue
            dt = local_dt(r["ts"])
            if (since and dt < since) or (until and dt >= until):
                continue
            if a.project and a.project.lower() not in (r.get("cwd") or "").lower():
                continue
            if a.model and a.model.lower() not in (r.get("model") or "").lower():
                continue
            first = dt if first is None or dt < first else first
            last = dt if last is None or dt > last else last
            k = key_for(r, a.by, dt)
            if a.by == "session" and (k not in session_labels or dt < session_labels[k][0]):
                session_labels[k] = (dt, r.get("cwd"))
            usd = cost(r, pricing, unknown)
            for g in (groups[k], by_model[k][model_label(r)] if a.by_model else None):
                if g is None:
                    continue
                g["calls"] += 1
                g["input"] += r["input_tokens"]
                g["output"] += r["output_tokens"]
                g["cache_write"] += r["cache_creation_input_tokens"]
                g["cache_read"] += r["cache_read_input_tokens"]
                g["cost"] += usd

    if not groups:
        print("no usage in that range")
        return

    if a.by == "session":  # label = first-seen date + session prefix + first folder
        label = {k: f"{session_labels[k][0]:%Y-%m-%d} {k[:8]} {os.path.basename(session_labels[k][1] or '?')}"
                 for k in groups}
        groups = {label[k]: g for k, g in groups.items()}
        by_model = {label[k]: m for k, m in by_model.items()}

    time_based = a.by in ("daily", "weekly", "monthly")
    rows = sorted(groups.items(), key=(lambda kv: kv[0]) if time_based else (lambda kv: -kv[1]["cost"]))
    if a.top:
        rows = rows[-a.top:] if time_based else rows[:a.top]
    total = dict.fromkeys(cols, 0)
    for _, g in groups.items():
        for c in cols:
            total[c] += g[c]

    def models_of(k):  # a row's per-model stats, most expensive first
        return sorted(by_model[k].items(), key=lambda kv: -kv[1]["cost"])

    if a.csv:
        w = csv.writer(sys.stdout)
        val = lambda g: [round(g[c], 4) if c == "cost" else g[c] for c in cols]
        if a.by_model:  # flat: one line per (row, model); no subtotal lines
            w.writerow([a.by, "model"] + cols)
            for k, _ in rows:
                for m, mg in models_of(k):
                    w.writerow([k, m] + val(mg))
            w.writerow(["TOTAL", ""] + val(total))
        else:
            w.writerow([a.by] + cols)
            for k, g in rows:
                w.writerow([k] + val(g))
            w.writerow(["TOTAL"] + val(total))
        return

    header = [a.by.capitalize(), "Calls", "Input", "Output", "Cache wr", "Cache rd", "Est. $"]

    def fmt(k, g):
        return [k, f"{g['calls']:,}", human(g["input"]), human(g["output"]),
                human(g["cache_write"]), human(g["cache_read"]), f"${g['cost']:,.2f}"]

    table = []
    for k, g in rows:
        table.append(fmt(k, g))
        if a.by_model:
            table += [fmt("  └ " + m, mg) for m, mg in models_of(k)]
    foot = fmt("TOTAL", total)
    widths = [max(len(str(x[i])) for x in [header, foot] + table) for i in range(len(header))]
    line = lambda cells: "  ".join(str(c).ljust(widths[0]) if i == 0 else str(c).rjust(widths[i])
                                   for i, c in enumerate(cells))
    print(line(header))
    print("  ".join("-" * w for w in widths))
    for t in table:
        print(line(t))
    print("  ".join("-" * w for w in widths))
    print(line(foot))
    print(f"\n{first:%Y-%m-%d} to {last:%Y-%m-%d} | costs estimated at Anthropic list prices "
          f"(Vertex billing may differ) | prices: {PRICING}")
    if unknown:
        print("WARNING: no price for " + ", ".join(f"{m} ({n} calls)" for m, n in unknown.items())
              + f" - add them to {PRICING}", file=sys.stderr)


if __name__ == "__main__":
    main()
