# diagnostico_huecos.py
import numpy as np
import pandas as pd
from motor.ingesta import leer_csv_tick

PATH = "datos/crudos/EURUSD_202501020200_202512312359.csv"
MAX_GAP = 4 * 3600
BINS = np.logspace(np.log10(0.001), np.log10(MAX_GAP), 120)

hist_datos = np.zeros(len(BINS) - 1)
hist_quotes = np.zeros(len(BINS) - 1)
top_gaps: list[tuple[float, pd.Timestamp]] = []

dow_first: dict[int, pd.Timestamp] = {}
dow_last: dict[int, pd.Timestamp] = {}
dow_count: dict[int, int] = {}

prev_ts_int: int | None = None
prev_quote_ts_int: int | None = None

for chunk in leer_csv_tick(PATH):
    ts = chunk["timestamp_utc"]
    dow = ts.dt.day_of_week.to_numpy()  # fix: dayofweek está deprecado
    ts_int = (
        ts.dt.tz_localize(None).to_numpy().view("int64")
    )  # µs desde epoch, sin copy
    lv = dow < 5  # Lun-Vie

    # ── gaps entre TODOS los ticks ──
    gaps_us = np.diff(ts_int)
    if prev_ts_int is not None:
        gaps_us = np.concatenate([[ts_int[0] - prev_ts_int], gaps_us])
    else:
        gaps_us = np.concatenate([[0], gaps_us])
    prev_ts_int = int(ts_int[-1])

    gsec = gaps_us / 1e6
    mask_h = lv & (gsec > 0) & (gsec <= MAX_GAP)
    h, _ = np.histogram(gsec[mask_h], bins=BINS)
    hist_datos += h

    # top 5 gaps del chunk (sin filtros, para inspección)
    top5 = np.argpartition(np.nan_to_num(gsec, nan=-1.0), -5)[-5:]
    for i in top5:
        if gsec[i] > 0:
            top_gaps.append((float(gsec[i]), ts.iloc[i]))

    # ── gaps entre ticks con bid+ask ──
    q = (chunk["bid"].notna() & chunk["ask"].notna()).to_numpy()
    if q.any():
        ts_q_int = ts_int[q]
        gaps_q_us = np.diff(ts_q_int)
        if prev_quote_ts_int is not None:
            gaps_q_us = np.concatenate([[ts_q_int[0] - prev_quote_ts_int], gaps_q_us])
        else:
            gaps_q_us = np.concatenate([[0], gaps_q_us])
        prev_quote_ts_int = int(ts_q_int[-1])

        gq = gaps_q_us / 1e6
        dow_q = dow[q]
        mask_q = (dow_q < 5) & (gq > 0) & (gq <= MAX_GAP)
        hq, _ = np.histogram(gq[mask_q], bins=BINS)
        hist_quotes += hq

    # ── calendario empírico por día de semana ──
    for d in np.unique(dow):
        idx = np.where(dow == d)[0]
        first_ts = ts.iloc[idx[0]]
        last_ts = ts.iloc[idx[-1]]
        n = len(idx)
        if d not in dow_first:
            dow_first[d] = first_ts
            dow_last[d] = last_ts
            dow_count[d] = n
        else:
            dow_first[d] = min(dow_first[d], first_ts)
            dow_last[d] = max(dow_last[d], last_ts)
            dow_count[d] += n


# ── salida ──
def percentiles(hist):
    cdf = np.cumsum(hist) / hist.sum()
    return {
        p: BINS[min(np.searchsorted(cdf, p / 100.0), len(BINS) - 2)]
        for p in (50, 90, 99, 99.9, 99.99)
    }, int(hist.sum())


def fmt(seg):
    if seg >= 3600:
        return f"{seg / 3600:.2f}h"
    if seg >= 60:
        return f"{seg / 60:.1f}m"
    if seg < 1:
        return f"{seg * 1000:.0f}ms"
    return f"{seg:.3f}s"


DIAS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]

for nombre, hist in [("TODOS los ticks", hist_datos), ("Solo bid+ask", hist_quotes)]:
    p, total = percentiles(hist)
    print(f"\n=== {nombre} — {total:,} gaps (Lun-Vie, <=4h) ===")
    for k, v in p.items():
        print(f"  p{k:<6}: {fmt(v):>10}")

print("\n=== top 20 gaps (sin filtros) ===")
for seg, t in sorted(top_gaps, reverse=True)[:20]:
    print(f"  {fmt(seg):>10}  ->  {t}  ({DIAS[t.dayofweek]})")

print("\n=== calendario empírico ===")
for d in sorted(dow_first):
    print(
        f"  {DIAS[d]}: {dow_count[d]:>12,} ticks | primer ts {dow_first[d].strftime('%H:%M:%S')} | último ts {dow_last[d].strftime('%H:%M:%S')}"
    )
