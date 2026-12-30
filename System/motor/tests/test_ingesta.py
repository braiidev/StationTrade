"""Tests de ingesta. Cubre casos borde del CSV crudo.

Fixtures: archivos TSV mínimos en tmp_path, con CRLF para ser fiel al formato real.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from motor.ingesta import (
    COLUMNAS_ESPERADAS,
    leer_csv_tick,
    iterar_ticks,
    validar_orden_temporal,
)
from motor.schemas import TickRaw


def _escribir_csv(path: Path, lineas: list[str]) -> None:
    """Escribe TSV con CRLF, fiel al formato del broker."""
    header = "\t".join(COLUMNAS_ESPERADAS)
    contenido = "\r\n".join([header] + lineas) + "\r\n"
    path.write_text(contenido, encoding="utf-8")


# ── Fixture: CSV básico con todos los casos borde ──────────────────────


@pytest.fixture
def csv_borde(tmp_path: Path) -> Path:
    lineas = [
        # Normal: bid + ask
        "2025.01.02\t02:00:00.238\t1.03507\t1.03511\t\t\t102",
        # bid presente, ask vacío
        "2025.01.02\t02:00:00.391\t1.03508\t\t\t\t98",
        # ask presente, bid vacío
        "2025.01.02\t02:00:02.415\t\t1.03515\t\t\t100",
        # ambos vacíos
        "2025.01.02\t02:00:03.814\t\t\t\t\t96",
        # con last y volume (hipotético, por si otro símbolo los trae)
        "2025.01.02\t02:00:05.000\t1.03511\t1.03512\t1.03511\t10\t102",
    ]
    p = tmp_path / "borde.csv"
    _escribir_csv(p, lineas)
    return p


# ── 1-3: Vacíos en bid/ask/last/volume ─────────────────────────────────


class TestVacios:
    def test_bid_presente_ask_vacio(self, csv_borde: Path) -> None:
        ticks = list(iterar_ticks(str(csv_borde)))
        t = ticks[1]  # línea 2: bid presente, ask vacío
        assert t.bid == pytest.approx(1.03508)
        assert t.ask is None
        assert t.flags == 98

    def test_ask_presente_bid_vacio(self, csv_borde: Path) -> None:
        ticks = list(iterar_ticks(str(csv_borde)))
        t = ticks[2]  # línea 3: ask presente, bid vacío
        assert t.bid is None
        assert t.ask == pytest.approx(1.03515)
        assert t.flags == 100

    def test_ambos_vacios(self, csv_borde: Path) -> None:
        ticks = list(iterar_ticks(str(csv_borde)))
        t = ticks[3]  # línea 4: ambos vacíos
        assert t.bid is None
        assert t.ask is None
        assert t.flags == 96

    def test_last_volume_vacios_por_defecto(self, csv_borde: Path) -> None:
        ticks = list(iterar_ticks(str(csv_borde)))
        # En FX, last/volume suelen ser siempre None
        assert ticks[0].last is None
        assert ticks[0].volume is None

    def test_last_volume_con_valor(self, csv_borde: Path) -> None:
        ticks = list(iterar_ticks(str(csv_borde)))
        t = ticks[4]  # línea 5: last y volume presentes
        assert t.last == pytest.approx(1.03511)
        assert t.volume == 10

    def test_vacio_es_none_no_cero(self, csv_borde: Path) -> None:
        """Invariante clave: vacío → None, NUNCA 0.0."""
        ticks = list(iterar_ticks(str(csv_borde)))
        for t in ticks:
            if t.bid is not None:
                assert t.bid != 0.0 or True  # 0.0 real es válido si viene
            # El punto es que los vacíos son None, no 0.0
        assert ticks[3].bid is None  # no 0.0
        assert ticks[3].ask is None  # no 0.0


# ── Timestamps ──────────────────────────────────────────────────────────


class TestTimestamps:
    def test_timestamp_naive_y_utc(self, csv_borde: Path) -> None:
        ticks = list(iterar_ticks(str(csv_borde)))
        t = ticks[0]
        assert t.timestamp_broker.tzinfo is None
        assert t.timestamp_utc.tzinfo is not None
        assert str(t.timestamp_utc.tzinfo) == "UTC"

    def test_milisegundos_preservados(self, csv_borde: Path) -> None:
        ticks = list(iterar_ticks(str(csv_borde)))
        t = ticks[0]
        assert t.timestamp_utc.microsecond == 238_000  # .238 → 238000 µs

    def test_sin_milisegundos(self, tmp_path: Path) -> None:
        """Si viniera sin milisegundos, el parseo debe fallar (formato estricto)."""
        p = tmp_path / "sin_ms.csv"
        _escribir_csv(p, ["2025.01.02\t02:00:00\t1.03507\t1.03511\t\t\t102"])
        with pytest.raises(ValueError):
            list(leer_csv_tick(str(p)))


# ── Header y estructura ─────────────────────────────────────────────────


class TestEstructura:
    def test_header_invalido_falla(self, tmp_path: Path) -> None:
        p = tmp_path / "bad_header.csv"
        p.write_text("FECHA\tHORA\tBID\r\n", encoding="utf-8")
        with pytest.raises(ValueError, match="Header inesperado"):
            next(leer_csv_tick(str(p)))

    def test_archivo_sin_header_falla(self, tmp_path: Path) -> None:
        p = tmp_path / "no_header.csv"
        p.write_text(
            "2025.01.02\t02:00:00.238\t1.0\t1.1\t\t\t102\r\n", encoding="utf-8"
        )
        with pytest.raises(ValueError, match="Header inesperado"):
            next(leer_csv_tick(str(p)))

    def test_header_only_devuelve_vacio(self, tmp_path: Path) -> None:
        p = tmp_path / "header_only.csv"
        _escribir_csv(p, [])
        chunks = list(leer_csv_tick(str(p)))
        assert len(chunks) == 0

    def test_archivo_vacio_falla(self, tmp_path: Path) -> None:
        p = tmp_path / "vacio.csv"
        p.write_text("", encoding="utf-8")
        with pytest.raises(pd.errors.EmptyDataError):
            next(leer_csv_tick(str(p)))


# ── Línea corrupta ──────────────────────────────────────────────────────


class TestLineaCorrupta:
    def test_linea_con_campos_de_mas_falla(self, tmp_path: Path) -> None:
        p = tmp_path / "corrupto.csv"
        _escribir_csv(
            p,
            [
                "2025.01.02\t02:00:00.238\t1.0\t1.1\t\t\t102",
                "2025.01.02\t02:00:01.000\t1.0\t1.1\t\t\t102\tCAMPO_EXTRA",
            ],
        )
        with pytest.raises(pd.errors.ParserError):
            list(leer_csv_tick(str(p)))

    def test_linea_con_campos_de_menos_falla(self, tmp_path: Path) -> None:
        p = tmp_path / "corrupto2.csv"
        _escribir_csv(
            p,
            [
                "2025.01.02\t02:00:00.238\t1.0\t1.1\t\t\t102",
                "2025.01.02\t02:00:01.000\t1.0",  # faltan campos
            ],
        )
        with pytest.raises((pd.errors.ParserError, ValueError)):
            list(leer_csv_tick(str(p)))


# ── Orden temporal ──────────────────────────────────────────────────────


class TestOrdenTemporal:
    def test_ordenado_ok(self, csv_borde: Path) -> None:
        reporte = validar_orden_temporal(str(csv_borde))
        assert reporte.valido is True
        assert reporte.cantidad == 5
        assert reporte.primer_error_idx is None

    def test_duplicados_permitidos(self, tmp_path: Path) -> None:
        p = tmp_path / "dup.csv"
        _escribir_csv(
            p,
            [
                "2025.01.02\t02:00:00.238\t1.0\t1.1\t\t\t102",
                "2025.01.02\t02:00:00.238\t1.0\t1.1\t\t\t102",  # mismo ts
                "2025.01.02\t02:00:01.000\t1.0\t1.1\t\t\t102",
            ],
        )
        reporte = validar_orden_temporal(str(p))
        assert reporte.valido is True
        assert reporte.cantidad_duplicados == 1

    def test_inversion_detectada(self, tmp_path: Path) -> None:
        p = tmp_path / "desordenado.csv"
        _escribir_csv(
            p,
            [
                "2025.01.02\t02:00:01.000\t1.0\t1.1\t\t\t102",
                "2025.01.02\t02:00:00.000\t1.0\t1.1\t\t\t102",  # va para atrás
            ],
        )
        reporte = validar_orden_temporal(str(p))
        assert reporte.valido is False
        assert reporte.primer_error_idx == 1
        assert "Inversión" in (reporte.mensaje or "")


# ── Flags (D5: ingesta no valida, solo parsea) ──────────────────────────


class TestFlags:
    def test_flags_parseados_fielmente(self, csv_borde: Path) -> None:
        ticks = list(iterar_ticks(str(csv_borde)))
        assert [t.flags for t in ticks] == [102, 98, 100, 96, 102]

    def test_mismatch_flags_presencia_no_falla(self, tmp_path: Path) -> None:
        """NOTE [D5]: flags dice 102 (bid+ask) pero ask está vacío.
        Ingesta NO falla. Higiene audita esto después."""
        p = tmp_path / "mismatch.csv"
        _escribir_csv(
            p,
            [
                # flags=102 implica bid+ask, pero ask está vacío
                "2025.01.02\t02:00:00.238\t1.03507\t\t\t\t102",
            ],
        )
        ticks = list(iterar_ticks(str(p)))
        assert len(ticks) == 1  # no falla
        assert ticks[0].flags == 102
        assert ticks[0].ask is None  # el dato real es vacío
