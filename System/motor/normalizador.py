"""Normalizador: OperacionBacktest → OperacionNormalizada en múltiplos de R.

Responsabilidad única: aritmética. Cero conocimiento de mercado (N1=b).

Invariantes:
- resultado_en_R = (resultado_bruto_pips - costes_pips) / riesgo_inicial_1R
- riesgo_inicial_1R <= 0 o NaN → rechazada. No frena el lote: se cuenta
  y se agrega advertencia con operacion_id + motivo.
- Inputs NaN → rechazados (defensivo: un NaN contaminaría la esperanza).
- esperanza/desviación solo sobre aceptadas (N3: None si muestra insuficiente).
"""

from __future__ import annotations

import math
import statistics

from .schemas import OperacionBacktest, OperacionNormalizada, ReporteNormalizador


def normalizar_operacion(op: OperacionBacktest) -> OperacionNormalizada | None:
    """Devuelve None si la operación no es normalizable (rechazo)."""
    if not op.riesgo_inicial_1R > 0:  # cubre <= 0 y NaN de un golpe
        return None
    if math.isnan(op.resultado_bruto_pips) or math.isnan(op.costes_pips):
        return None

    resultado_en_R = (op.resultado_bruto_pips - op.costes_pips) / op.riesgo_inicial_1R
    return OperacionNormalizada(
        operacion_id=op.operacion_id,
        estrategia_id=op.estrategia_id,
        version_reglas=op.version_reglas,
        resultado_bruto_pips=op.resultado_bruto_pips,
        resultado_en_R=resultado_en_R,
        costes_aplicados_pips=op.costes_pips,
    )


def _motivo_rechazo(op: OperacionBacktest) -> str:
    if not op.riesgo_inicial_1R > 0:
        return f"riesgo_inicial_1R inválido ({op.riesgo_inicial_1R})"
    return "input NaN (resultado_bruto_pips o costes_pips)"


def normalizar_lote(
    operaciones: list[OperacionBacktest],
) -> tuple[list[OperacionNormalizada], ReporteNormalizador]:
    """Orquesta el lote completo. Nunca falla por una operación inválida."""
    aceptadas: list[OperacionNormalizada] = []
    advertencias: list[str] = []
    rechazadas = 0

    for op in operaciones:
        normalizada = normalizar_operacion(op)
        if normalizada is None:
            rechazadas += 1
            advertencias.append(f"{op.operacion_id}: {_motivo_rechazo(op)}")
        else:
            aceptadas.append(normalizada)

    n = len(aceptadas)
    valores_R = [op_norm.resultado_en_R for op_norm in aceptadas]
    esperanza = statistics.fmean(valores_R) if n > 0 else None
    desviacion = statistics.stdev(valores_R) if n > 1 else None

    reporte = ReporteNormalizador(
        operaciones_totales=len(operaciones),
        operaciones_validas=len(aceptadas),
        operaciones_rechazadas=rechazadas,
        esperanza_en_R=esperanza,
        desviacion_en_R=desviacion,
        advertencias=advertencias,
    )

    return aceptadas, reporte
