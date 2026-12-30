# diagnostico_flags_temporal.py
import pandas as pd
from motor.ingesta import leer_csv_tick

path = "datos/crudos/EURUSD_202501020200_202512312359.csv"
LOW = 6

grupos = []
for chunk in leer_csv_tick(path):
    hi0 = chunk[(chunk["flags"] & ~LOW) == 0]  # flags en {2,4,6}
    if len(hi0):
        grupos.append(hi0[["timestamp_utc", "flags"]])

hi0 = pd.concat(grupos)
print(f"total bits altos=0: {len(hi0):,}")
print("\npor hora del día:")
print(hi0["timestamp_utc"].dt.hour.value_counts().sort_index())
print("\npor día (primeros 15):")
print(hi0["timestamp_utc"].dt.date.value_counts().sort_index().head(15))
