# validacion_cruzada_completa.py — muestra dura: boundary de mes + post-finde + aleatorio
import numpy as np
import pandas as pd
from pathlib import Path
from motor.resampleo import resamplear

PIP = 0.0001

# 1. Nuestras velas
parquets = sorted(Path("datos/limpios").glob("EURUSD_tick_*.parquet"))
df_velas, _ = resamplear(parquets, timeframe="5min")
nuestras = df_velas[
    ["timestamp_inicio", "open_bid", "high_bid", "low_bid", "close_bid"]
]

# 2. Velas del broker
broker = pd.read_csv("datos/crudos/EURUSD_M5_202501020200_202512312355.csv", sep="\t")
broker["timestamp"] = pd.to_datetime(
    broker["<DATE>"] + " " + broker["<TIME>"], format="%Y.%m.%d %H:%M:%S"
).dt.tz_localize("UTC")
broker = broker.set_index("timestamp")

# 3. Selección de casos
casos: dict[str, pd.Timestamp] = {}
ene = nuestras[nuestras["timestamp_inicio"].dt.month == 1]
casos["primera_vela"] = nuestras["timestamp_inicio"].iloc[0]
casos["ultima_vela_ene"] = ene["timestamp_inicio"].iloc[-1]
feb = nuestras[nuestras["timestamp_inicio"].dt.month == 2]
casos["primera_vela_feb"] = feb["timestamp_inicio"].iloc[0]
lunes = nuestras[nuestras["timestamp_inicio"].dt.day_of_week == 0]
for mes in range(1, 13):
    lm = lunes[lunes["timestamp_inicio"].dt.month == mes]
    if len(lm):
        casos[f"lunes_post_finde_{mes:02d}"] = lm["timestamp_inicio"].iloc[0]
rng = np.random.default_rng(42)
idx = rng.choice(len(nuestras), size=20, replace=False)
for k, i in enumerate(idx):
    casos[f"aleatoria_{k:02d}"] = nuestras["timestamp_inicio"].iloc[int(i)]

# 4. Comparación OHLC bid
print(f"{'caso':26} {'timestamp':26} {'max_diff':>10}  veredicto")
print("-" * 78)
fallos = 0
for nombre, ts in casos.items():
    if ts not in broker.index:
        print(f"{nombre:26} {str(ts):26} {'—':>10}  SIN VELA EN BROKER")
        continue
    v = nuestras[nuestras["timestamp_inicio"] == ts].iloc[0]
    b = broker.loc[ts]
    diffs = [
        abs(v["open_bid"] - b["<OPEN>"]),
        abs(v["high_bid"] - b["<HIGH>"]),
        abs(v["low_bid"] - b["<LOW>"]),
        abs(v["close_bid"] - b["<CLOSE>"]),
    ]
    md = max(diffs)
    if md > PIP:
        fallos += 1
        print(f"{nombre:26} {str(ts):26} {md:>10.5f}  ❌ > 1 pip")
    else:
        print(f"{nombre:26} {str(ts):26} {md:>10.5f}  ✓")

print("-" * 78)
print(f"total casos: {len(casos)} | fallos > 1 pip: {fallos}")
