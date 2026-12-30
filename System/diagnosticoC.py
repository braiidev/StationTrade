# diagnosticoC.py
import pandas as pd
from motor.ingesta import leer_csv_tick

path = "datos/crudos/EURUSD_202501020200_202512312359.csv"
DIAS = {"2025-03-28", "2025-04-04", "2025-04-08"}


def stats(chunk: pd.DataFrame, tag: str) -> dict:
    both = chunk["bid"].notna() & chunk["ask"].notna()
    spread = chunk.loc[both, "ask"] - chunk.loc[both, "bid"]
    return {
        "ticks": len(chunk),
        "con_bid_ask": int(both.sum()),
        "spread_min": float(spread.min()) if len(spread) else None,
        "spread_max": float(spread.max()) if len(spread) else None,
        "spread_negativos": int((spread < 0).sum()) if len(spread) else None,
    }


acum = {"dias_flag0": [], "resto": []}

for chunk in leer_csv_tick(path):
    fecha = chunk["timestamp_utc"].dt.strftime("%Y-%m-%d")
    mask_dias = fecha.isin(DIAS)
    if mask_dias.any():
        acum["dias_flag0"].append(stats(chunk[mask_dias], "dias_flag0"))
    if (~mask_dias).any():
        acum["resto"].append(stats(chunk[~mask_dias], "resto"))

for grupo, partes in acum.items():
    if not partes:
        continue
    df = pd.DataFrame(partes).sum(numeric_only=True)
    print(f"\n=== {grupo} ===")
    print(f"ticks: {int(df['ticks']):,}")
    print(f"con bid+ask: {int(df['con_bid_ask']):,}")
    print(f"spread min: {df['spread_min']:.5f}")
    print(f"spread max: {df['spread_max']:.5f}")
    print(f"spreads negativos (bid>ask): {int(df['spread_negativos']):,}")
