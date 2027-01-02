# smoke_holdout.py
# IMPORTANTE: este smoke NO abre el holdout. Valida el split y el cerrojo.
from pathlib import Path
from motor.ingesta import leer_csv_tick  # noqa: F401  (no se usa, documenta el origen)
from motor.resampleo import resamplear
from motor.holdout import cargar_holdout, crear_manifest, estado
from motor.schemas import HoldoutCerradoError

VELAS = Path("datos/velas/EURUSD_M5_2025.parquet")

# Paso 0: materializar velas (gap del spec — Resampleo no persistía a disco)
# if not VELAS.exists():
#     VELAS.parent.mkdir(parents=True, exist_ok=True)
#     parquets = sorted(Path("datos/limpios").glob("EURUSD_tick_*.parquet"))
#     print(f"Resampleando {len(parquets)} parquets → velas... (~1-2 min)")
#     df_velas, _ = resamplear(parquets, timeframe="5min")
#     df_velas.to_parquet(VELAS, index=False)
#     print(f"Velas materializadas: {VELAS} ({VELAS.stat().st_size / 1e6:.1f} MB)")
if not VELAS.exists():
    raise FileNotFoundError(
        "El maestro de velas fue borrado post-split (decisión de gobernanza). "
        "No re-correr este smoke sin re-crear el split desde cero."
    )

# Paso 1: crear manifest
print("\nCreando manifest...")
manifest = crear_manifest(velas_fuente=VELAS)

# Paso 2: estado del split
print("\n=== Estado del Split ===")
for k, v in estado(manifest).items():
    print(f"  {k}: {v}")

# Paso 3: verificar el cerrojo
print("\n=== Verificación del cerrojo ===")
try:
    cargar_holdout(manifest)
    print("  ❌ FALLA GRAVE: el holdout se cargó estando cerrado")
except HoldoutCerradoError as e:
    print(f"  ✓ Rechazo duro funcionando: {e}")

print(f"\nManifiesto persistido en: {manifest.ruta}")
