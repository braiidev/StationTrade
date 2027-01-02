"""Tests del Normalizador.

Los 6 casos borde del spec del ingeniero, ajustados a N1=b (el signo del
bruto llega resuelto del Simulador; acá se verifica passthrough, no cálculo).
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from motor.normalizador import normalizar_lote, normalizar_operacion
from motor.schemas import OperacionBacktest


def _op(
    bruto: float = 40.0,
    riesgo: float = 20.0,
    costes: float = 0.0,
    op_id: str = "op_test",
) -> OperacionBacktest:
    return OperacionBacktest(
        operacion_id=op_id,
        estrategia_id="estrategia_test",
        version_reglas=1,
        timestamp_entrada=datetime(2025, 6, 2, 10, 0, tzinfo=timezone.utc),
        timestamp_salida=datetime(2025, 6, 2, 12, 0, tzinfo=timezone.utc),
        resultado_bruto_pips=bruto,
        riesgo_inicial_1R=riesgo,
        costes_pips=costes,
    )


class TestRechazos:
    def test_riesgo_cero_rechaza_y_el_lote_sigue(self):
        lote = [_op(riesgo=0.0, op_id="mala"), _op(op_id="buena")]
        aceptadas, reporte = normalizar_lote(lote)
        assert len(aceptadas) == 1
        assert aceptadas[0].operacion_id == "buena"
        assert reporte.operaciones_rechazadas == 1
        assert any("mala" in a for a in reporte.advertencias)

    def test_riesgo_negativo_rechaza(self):
        assert normalizar_operacion(_op(riesgo=-5.0)) is None

    def test_riesgo_nan_rechaza(self):
        assert normalizar_operacion(_op(riesgo=float("nan"))) is None

    def test_bruto_nan_rechaza(self):
        assert normalizar_operacion(_op(bruto=float("nan"))) is None


class TestAritmetica:
    def test_passthrough_de_signo_long_y_short(self):
        """N1=b: el signo lo resuelve el Simulador; el Normalizador no lo toca."""
        long_ganadora = normalizar_operacion(_op(bruto=40.0))
        short_perdedora = normalizar_operacion(_op(bruto=-15.0))
        assert long_ganadora.resultado_en_R == pytest.approx(2.0)
        assert short_perdedora.resultado_en_R == pytest.approx(-0.75)

    def test_costes_superan_bruto_da_r_negativo_sin_error(self):
        """Ganadora en precio, perdedora neta tras costes."""
        norm = normalizar_operacion(_op(bruto=10.0, costes=30.0, riesgo=20.0))
        assert norm.resultado_en_R == pytest.approx(-1.0)

    def test_formula_exacta(self):
        norm = normalizar_operacion(_op(bruto=40.0, costes=10.0, riesgo=20.0))
        assert norm.resultado_en_R == pytest.approx(1.5)
        assert norm.costes_aplicados_pips == pytest.approx(10.0)


class TestReporte:
    def test_lote_vacio_sin_division_por_cero(self):
        aceptadas, reporte = normalizar_lote([])
        assert aceptadas == []
        assert reporte.operaciones_totales == 0
        assert reporte.operaciones_validas == 0
        assert reporte.esperanza_en_R is None
        assert reporte.desviacion_en_R is None

    def test_lote_de_una_operacion_desviacion_none(self):
        """N3: n=1 → desviación None, no 0.0."""
        _, reporte = normalizar_lote([_op(bruto=40.0)])
        assert reporte.esperanza_en_R == pytest.approx(2.0)
        assert reporte.desviacion_en_R is None

    def test_estadisticas_manualmente_verificables(self):
        # R = [1.0, 3.0] → esperanza 2.0, stdev muestral sqrt(2)
        lote = [_op(bruto=20.0), _op(bruto=60.0)]
        _, reporte = normalizar_lote(lote)
        assert reporte.esperanza_en_R == pytest.approx(2.0)
        assert reporte.desviacion_en_R == pytest.approx(2**0.5)
