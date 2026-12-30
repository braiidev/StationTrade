# diagnostico_flags.py
from collections import defaultdict
from motor.ingesta import leer_csv_tick

path = "datos/crudos/EURUSD_202501020200_202512312359.csv"
LOW = 6  # bits de presencia: 2=bid, 4=ask

desacople_low = 0
crosstab = defaultdict(int)

for chunk in leer_csv_tick(path):
    bid_p = chunk["bid"].notna()
    ask_p = chunk["ask"].notna()
    esperado = (2 * bid_p + 4 * ask_p).astype("int32")
    desacople_low += int(((chunk["flags"] & LOW) != esperado).sum())

    g = chunk.groupby(["flags", bid_p, ask_p]).size()
    for (flag, bp, ap), n in g.items():
        crosstab[(int(flag), bool(bp), bool(ap))] += int(n)

print(f"desacople bits bajos (& {LOW}): {desacople_low}")
print(f"\n{'flag':>4}  {'bid':>5}  {'ask':>5}  {'filas':>12}")
for flag, bp, ap in sorted(crosstab):
    print(f"{flag:>4}  {str(bp):>5}  {str(ap):>5}  {crosstab[(flag, bp, ap)]:>12,}")
