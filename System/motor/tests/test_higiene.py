"""Tests de higiene.

Cubre:
- Marcado de bid/ask faltantes (bits bajos de flags).
- Duplicados (incluyendo boundary entre chunks).
- Fuera de sesión (defensivo, no se activa con datos reales).
- Huecos > umbral.
- Descarte de ticks sin quotes + conteo preservado.
- Escritura parquet mensual.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from motor.higiene import (
    UMBRAL_HUECOS_SEG,
    aplicar_higiene,
    detectar_huecos,
    marcar_duplicados,
    marcar_fuera_de_sesion,
    marcar_presencia,
)
from motor.schemas import (
    ESTADO_AMBOS_FALTANTES,
    ESTADO_ASK_FALTANTE,
    ESTADO_BID_FALTANTE,
    ESTADO_DUPLICADO,
    ESTADO_FUERA_DE_SESION,
)


def _chunk_ejemplo(n_filas: int, **overrides) -> pd.DataFrame:
    """Chunk mínimo para tests."""
    data = {
        "timestamp_broker": pd.to_datetime(["2025-01-02 02:00:00.238"] * n_filas),
        "timestamp_utc": pd.to_datetime(
            ["2025-01-02 02:00:00.238"] * n_filas, utc=True
        ),
        "bid": [1.03507] * n_filas,
        "ask": [1.03511] * n_filas,
        "last": [pd.NA] * n_filas,
        "volume": [pd.NA] * n_filas,
        "flags": [102] * n_filas,
    }
    data.update(overrides)
    return pd.DataFrame(data)


class TestMarcarPresencia:
    def test_bid_ask_presentes(self):
        chunk = _chunk_ejemplo(n_filas=1, flags=[102])
        estados = marcar_presencia(chunk)
        assert estados.iloc[0] == 0  # válido

    def test_bid_faltante(self):
        chunk = _chunk_ejemplo(n_filas=1, flags=[100])  # solo ask
        estados = marcar_presencia(chunk)
        assert estados.iloc[0] == ESTADO_BID_FALTANTE

    def test_ask_faltante(self):
        chunk = _chunk_ejemplo(n_filas=1, flags=[98])  # solo bid
        estados = marcar_presencia(chunk)
        assert estados.iloc[0] == ESTADO_ASK_FALTANTE

    def test_ambos_faltantes(self):
        chunk = _chunk_ejemplo(n_filas=1, flags=[96])  # ninguno
        estados = marcar_presencia(chunk)
        assert estados.iloc[0] == ESTADO_AMBOS_FALTANTES


class TestMarcarDuplicados:
    def test_sin_duplicados(self):
        chunk = _chunk_ejemplo(
            n_filas=2,
            timestamp_utc=pd.to_datetime(
                ["2025-01-02 02:00:00.238", "2025-01-02 02:00:01.000"], utc=True
            ),
            flags=[102, 102],
        )
        estados, ts_ult = marcar_duplicados(chunk, None)
        assert estados.sum() == 0
        assert (
            ts_ult == pd.Timestamp("2025-01-02 02:00:01.000", tz="UTC").to_pydatetime()
        )

    def test_duplicados_internos(self):
        chunk = _chunk_ejemplo(
            n_filas=2,
            timestamp_utc=pd.to_datetime(
                ["2025-01-02 02:00:00.238", "2025-01-02 02:00:00.238"], utc=True
            ),
            flags=[102, 102],
        )
        estados, _ = marcar_duplicados(chunk, None)
        assert estados.iloc[0] == ESTADO_DUPLICADO
        assert estados.iloc[1] == ESTADO_DUPLICADO

    def test_duplicado_en_boundary(self):
        chunk = _chunk_ejemplo(
            n_filas=1,
            timestamp_utc=pd.to_datetime(["2025-01-02 02:00:01.000"], utc=True),
            flags=[102],
        )
        ts_anterior = pd.Timestamp("2025-01-02 02:00:01.000", tz="UTC").to_pydatetime()
        estados, _ = marcar_duplicados(chunk, ts_anterior)
        assert estados.iloc[0] == ESTADO_DUPLICADO


class TestMarcarFueraDeSesion:
    def test_dia_de_semana(self):
        chunk = _chunk_ejemplo(n_filas=1)  # Jueves
        estados = marcar_fuera_de_sesion(chunk)
        assert estados.iloc[0] == 0

    def test_fin_de_semana(self):
        chunk = _chunk_ejemplo(
            n_filas=1,
            timestamp_utc=pd.to_datetime(
                ["2025-01-04 12:00:00.000"], utc=True
            ),  # Sábado
        )
        estados = marcar_fuera_de_sesion(chunk)
        assert estados.iloc[0] == ESTADO_FUERA_DE_SESION


class TestDetectarHuecos:
    def test_sin_huecos(self):
        chunk = _chunk_ejemplo(
            n_filas=2,
            timestamp_utc=pd.to_datetime(
                ["2025-01-02 02:00:00.000", "2025-01-02 02:00:01.000"], utc=True
            ),
            flags=[102, 102],
        )
        huecos, _ = detectar_huecos(chunk, None)
        assert len(huecos) == 0

    def test_hueco_mayor_a_umbral(self):
        chunk = _chunk_ejemplo(
            n_filas=2,
            timestamp_utc=pd.to_datetime(
                ["2025-01-02 02:00:00.000", "2025-01-02 02:01:00.000"], utc=True
            ),
            flags=[102, 102],
        )
        huecos, _ = detectar_huecos(chunk, None)
        assert len(huecos) == 1
        assert huecos[0].duracion_segundos == 60.0

    def test_hueco_en_boundary(self):
        chunk = _chunk_ejemplo(
            n_filas=1,
            timestamp_utc=pd.to_datetime(["2025-01-02 02:01:00.000"], utc=True),
            flags=[102],
        )
        ts_anterior = pd.Timestamp("2025-01-02 02:00:00.000", tz="UTC").to_pydatetime()
        huecos, _ = detectar_huecos(chunk, ts_anterior)
        assert len(huecos) == 1
        assert huecos[0].duracion_segundos == 60.0


class TestAplicarHigiene:
    def test_descartar_sin_quotes_preserva_conteo(self, tmp_path: Path):
        """H1: ticks sin quotes se descartan del output, pero se cuentan."""
        chunks = iter(
            [
                _chunk_ejemplo(
                    n_filas=2,
                    timestamp_utc=pd.to_datetime(
                        ["2025-01-02 02:00:00.000", "2025-01-02 02:00:01.000"], utc=True
                    ),
                    flags=[102, 96],  # segundo sin quotes
                )
            ]
        )
        reporte = aplicar_higiene(chunks, tmp_path)
        assert reporte.total_ticks == 2
        assert reporte.descartados_sin_quotes == 1
        assert reporte.conteo_por_estado.get(ESTADO_AMBOS_FALTANTES, 0) == 1

    def test_escribe_parquet_mensual(self, tmp_path: Path):
        chunks = iter(
            [
                _chunk_ejemplo(
                    n_filas=1,
                    timestamp_utc=pd.to_datetime(["2025-01-02 02:00:00.000"], utc=True),
                    flags=[102],
                )
            ]
        )
        aplicar_higiene(chunks, tmp_path)
        parquet = tmp_path / "EURUSD_tick_2025-01.parquet"
        assert parquet.exists()
        df = pd.read_parquet(parquet)
        assert len(df) == 1
        assert "estados" in df.columns
        assert df["estados"].iloc[0] == 0

    def test_chunk_cruza_boundary_de_mes(self, tmp_path: Path):
        """Bug real del smoke: chunk que arranca viernes 31/ene y termina
        lunes 3/feb (el hueco de finde queda DENTRO del chunk).
        H2: cada mes debe ir exactamente a SU parquet."""
        chunks = iter(
            [
                _chunk_ejemplo(
                    n_filas=2,
                    timestamp_broker=pd.to_datetime(
                        [
                            "2025-01-31 23:59:59.000",
                            "2025-02-03 00:00:01.000",
                        ]
                    ),
                    timestamp_utc=pd.to_datetime(
                        [
                            "2025-01-31 23:59:59.000",
                            "2025-02-03 00:00:01.000",
                        ],
                        utc=True,
                    ),
                    flags=[102, 102],
                )
            ]
        )
        aplicar_higiene(chunks, tmp_path)

        pq_ene = tmp_path / "EURUSD_tick_2025-01.parquet"
        pq_feb = tmp_path / "EURUSD_tick_2025-02.parquet"
        assert pq_ene.exists()
        assert pq_feb.exists()

        df_ene = pd.read_parquet(pq_ene)
        df_feb = pd.read_parquet(pq_feb)
        assert len(df_ene) == 1
        assert len(df_feb) == 1
        assert df_ene["timestamp_utc"].iloc[0].month == 1
        assert df_feb["timestamp_utc"].iloc[0].month == 2
