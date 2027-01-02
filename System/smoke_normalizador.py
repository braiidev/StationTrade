# smoke_normalizador.py — verificación manual contra números calculados a mano
from datetime import datetime, timezone
from motor.normalizador import normalizar_lote
from motor.schemas import OperacionBacktest


def op(op_id, bruto, riesgo, costes=0.0):
    return OperacionBacktest(
        operacion_id=op_id,
        estrategia_id="smoke",
        version_reglas=1,
        timestamp_entrada=datetime(2025, 6, 2, tzinfo=timezone.utc),
        timestamp_salida=datetime(2025, 6, 2, 1, tzinfo=timezone.utc),
        resultado_bruto_pips=bruto,
        riesgo_inicial_1R=riesgo,
        costes_pips=costes,
    )


lote = [
    op("op1", bruto=40.0, riesgo=20.0),  # → 2.0R exacto
    op("op2", bruto=40.0, riesgo=20.0, costes=10.0),  # → 1.5R
    op("op3", bruto=-20.0, riesgo=20.0, costes=5.0),  # → -1.25R
    op("op4", bruto=100.0, riesgo=0.0),  # → RECHAZADA
    op("op5", bruto=10.0, riesgo=20.0, costes=30.0),  # → -1.0R (ganadora neta negativa)
]

esperado = {"op1": 2.0, "op2": 1.5, "op3": -1.25, "op5": -1.0}

aceptadas, reporte = normalizar_lote(lote)

print("=== Verificación manual ===")
ok = True
for norm in aceptadas:
    exp = esperado[norm.operacion_id]
    match = abs(norm.resultado_en_R - exp) < 1e-12
    ok &= match
    print(
        f"  {norm.operacion_id}: {norm.resultado_en_R:+.4f}R "
        f"(esperado {exp:+.4f}) {'✓' if match else '❌'}"
    )

print(f"\n=== Reporte ===")
print(f"  totales: {reporte.operaciones_totales} (esperado 5)")
print(f"  válidas: {reporte.operaciones_validas} (esperado 4)")
print(f"  rechazadas: {reporte.operaciones_rechazadas} (esperado 1)")
print(f"  esperanza:  {reporte.esperanza_en_R:+.4f}R (esperado +0.3125)")
print(f"  desviación: {reporte.desviacion_en_R:.4f} (esperado ≈1.6755)")
print(f"  advertencias: {reporte.advertencias}")

# esperanza a mano: (2.0 + 1.5 - 1.25 - 1.0) / 4 = 0.3125
ok &= abs(reporte.esperanza_en_R - 0.3125) < 1e-12
ok &= reporte.operaciones_rechazadas == 1

print(f"\n{'✓ SMOKE OK' if ok else '❌ SMOKE FALLÓ'}")
