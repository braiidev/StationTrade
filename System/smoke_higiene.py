# smoke_higiene.py
from pathlib import Path
from motor.ingesta import leer_csv_tick
from motor.higiene import aplicar_higiene
import pandas as pd

CSV = "datos/crudos/EURUSD_202501020200_202512312359.csv"
OUT = Path("datos/limpios")

print("Iniciando higiene sobre CSV real... (esto tarda ~5-8 min)")
reporte = aplicar_higiene(leer_csv_tick(CSV), OUT)

print("\n=== Reporte de Higiene ===")
print(f"Rango fechas : {reporte.rango_fechas}")
print(f"Total ticks  : {reporte.total_ticks:,}")
print(
    f"Descartados  : {reporte.descartados_sin_quotes:,} "
    f"({100 * reporte.descartados_sin_quotes / reporte.total_ticks:.2f}%)"
)
print(f"Estados      : {reporte.conteo_por_estado}")
print(f"Huecos (>30s): {len(reporte.huecos_detectados)}")

if reporte.huecos_detectados:
    top5 = sorted(
        reporte.huecos_detectados, key=lambda h: h.duracion_segundos, reverse=True
    )[:5]
    print("Top 5 huecos:")
    for h in top5:
        print(
            f"  {h.inicio_utc.strftime('%Y-%m-%d %H:%M:%S')} → "
            f"{h.fin_utc.strftime('%Y-%m-%d %H:%M:%S')} ({h.duracion_segundos:.0f}s)"
        )

print("\n=== Validación Parquet ===")
parquet = OUT / "EURUSD_tick_2025-01.parquet"
if parquet.exists():
    df = pd.read_parquet(parquet)
    print(f"Shape        : {df.shape}")
    print(f"Dtypes       :\n{df.dtypes}")
    print(f"Primeros ts  : {df['timestamp_utc'].iloc[0]}")
    print(f"Últimos ts   : {df['timestamp_utc'].iloc[-1]}")

    size_csv = Path(CSV).stat().st_size / 1e9
    size_pq = parquet.stat().st_size / 1e6
    print(f"\nTamaño CSV   : {size_csv:.2f} GB")
    print(
        f"Tamaño Parquet: {size_pq:.1f} MB (compresión ~{size_csv / (size_pq / 1000):.1f}x)"
    )
else:
    print("ERROR: No se generó el parquet.")

# Verificación de frontera mensual (el bug que estamos cerrando)
import glob

for f in sorted(glob.glob(str(OUT / "*.parquet"))):
    df = pd.read_parquet(f, columns=["timestamp_utc"])
    mes_archivo = Path(f).stem.replace("EURUSD_tick_", "")
    meses_datos = df["timestamp_utc"].dt.strftime("%Y-%m").unique()
    ok = "OK" if list(meses_datos) == [mes_archivo] else "CONTAMINADO"
    print(f"  {Path(f).name}: {len(df):>10,} ticks | meses: {list(meses_datos)} | {ok}")
