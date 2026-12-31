# validar_tickvol.py — verificar la hipótesis TICKVOL con evidencia, no intuición
from pathlib import Path
import pandas as pd
from motor.ingesta import leer_csv_tick
from motor.resampleo import resamplear

TS = pd.Timestamp("2025-01-02 02:00:00", tz="UTC")
TICKVOL_BROKER = 242

# 1. n_ticks de la vela según Resampleo
parquets = sorted(Path("datos/limpios").glob("EURUSD_tick_*.parquet"))
df_velas, _ = resamplear(parquets, timeframe="5min")
n_ticks_vela = int(df_velas.loc[df_velas["timestamp_inicio"] == TS, "n_ticks"].iloc[0])

# 2. conteos alternativos desde los ticks crudos de esa ventana
df_ticks = pd.read_parquet("datos/limpios/EURUSD_tick_2025-01.parquet")
mask = (df_ticks["timestamp_utc"] >= TS) & (
    df_ticks["timestamp_utc"] < TS + pd.Timedelta("5min")
)
ventana = df_ticks[mask]

ambos = int((ventana["bid"].notna() & ventana["ask"].notna()).sum())
alguno = int((ventana["bid"].notna() | ventana["ask"].notna()).sum())
estados_0 = int((ventana["estados"] == 0).sum())

print(f"tickvol broker       : {TICKVOL_BROKER}")
print(
    f"n_ticks resampleo    : {n_ticks_vela}  → match: {n_ticks_vela == TICKVOL_BROKER}"
)
print(f"ticks bid+ask        : {ambos}  → match: {ambos == TICKVOL_BROKER}")
print(f"ticks >=1 lado       : {alguno}  → match: {alguno == TICKVOL_BROKER}")
print(f"estados==0           : {estados_0}  → match: {estados_0 == TICKVOL_BROKER}")
