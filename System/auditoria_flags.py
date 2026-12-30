from collections import Counter
from motor.ingesta import leer_csv_tick

path = "datos/crudos/EURUSD_202501020200_202512312359.csv"
desacoples = 0
por_flag: Counter = Counter()

for chunk in leer_csv_tick(path):
    por_flag.update(chunk["flags"].value_counts().to_dict())
    esperado = (
        96
        + 2 * chunk["bid"].notna().astype("int32")
        + 4 * chunk["ask"].notna().astype("int32")
    )
    desacoples += int((chunk["flags"] != esperado).sum())

print("distribución flags:", dict(sorted(por_flag.items())))
print("desacoples flags↔presencia:", desacoples)
