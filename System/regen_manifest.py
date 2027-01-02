# regen_manifest.py — regenera el manifest con la nota corregida (opción b)
from pathlib import Path
from motor.holdout import crear_manifest, cargar_holdout, estado
from motor.schemas import HoldoutCerradoError

VELAS = Path("datos/velas/EURUSD_M5_2025.parquet")
assert VELAS.exists(), "El maestro ya fue borrado — no se puede regenerar"

m = crear_manifest(velas_fuente=VELAS, forzar_nuevo=True)
for k, v in estado(m).items():
    print(f"  {k}: {v}")

try:
    cargar_holdout(m)
    print("❌ FALLA GRAVE: el holdout se cargó estando cerrado")
except HoldoutCerradoError:
    print("✓ cerrojo operativo tras regeneración")
