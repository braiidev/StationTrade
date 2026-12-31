# smoke_resampleo.py
from pathlib import Path
from motor.resampleo import resamplear
import pandas as pd

PARQUETS_DIR = Path("datos/limpios")
parquets = sorted(PARQUETS_DIR.glob("EURUSD_tick_*.parquet"))

print(f"Encontrados {len(parquets)} parquets")
print("Iniciando resampleo... (esto tarda ~1-2 min)")

df_velas, reporte = resamplear(parquets, timeframe="5min")

print("\n=== Reporte de Resampleo ===")
print(f"Timeframe          : {reporte.timeframe}")
print(f"Rango fechas       : {reporte.rango_fechas}")
print(f"Total velas        : {reporte.total_velas:,}")
print(
    f"Velas vacías       : {reporte.velas_vacias:,} "
    f"({100 * reporte.velas_vacias / reporte.total_velas:.2f}%)"
)
print(
    f"Velas planas       : {reporte.velas_planas:,} "
    f"({100 * reporte.velas_planas / reporte.total_velas:.2f}%)"
)
print(
    f"Datos incompletos  : {reporte.velas_datos_incompletos:,} "
    f"({100 * reporte.velas_datos_incompletos / reporte.total_velas:.2f}%)"
)

print("\n=== Validación DataFrame ===")
print(f"Shape              : {df_velas.shape}")
print(f"Dtypes             :\n{df_velas.dtypes}")
print(f"\nPrimeras velas:\n{df_velas.head()}")
print(f"\nÚltimas velas:\n{df_velas.tail()}")

# Verificaciones de integridad
weekend = df_velas[df_velas["timestamp_inicio"].dt.day_of_week >= 5]
print(f"\nVelas en fin de semana: {len(weekend)} (debe ser 0)")

# Gaps en la grilla (esperables en boundaries de día)
diffs = df_velas["timestamp_inicio"].diff().dropna()
expected_gap = pd.Timedelta("5min")
unexpected_gaps = diffs[diffs != expected_gap]
print(f"Gaps != 5min en la grilla: {len(unexpected_gaps)}")
if len(unexpected_gaps) > 0:
    print("Top 5 gaps:")
    for idx in unexpected_gaps.nlargest(5).index:
        print(
            f"  {df_velas['timestamp_inicio'].iloc[idx - 1]} → "
            f"{df_velas['timestamp_inicio'].iloc[idx]} "
            f"({diffs[idx]})"
        )
total_ticks_en_velas = int(df_velas["n_ticks"].sum())
print(f"\n=== Chequeo de Conservación ===")
print(f"Suma n_ticks en velas: {total_ticks_en_velas:,}")
print(f"Esperado (de Higiene): 24,045,111")
if total_ticks_en_velas == 24_045_111:
    print("✓ CONSERVACIÓN OK — ningún tick se perdió ni duplicó")
else:
    diferencia = total_ticks_en_velas - 24_045_111
    print(f"✗ CONSERVACIÓN FALLIDA — diferencia: {diferencia:+,} ticks")
    print("  Posible bug en carry entre parquets o en el reindex")
