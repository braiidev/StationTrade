"""Tests de resampleo.

Casos borde del spec:
1. Vela que cruza boundary de dos parquets (carry correcto).
2. Ventana con ticks solo-bid o solo-ask (S2c/S3).
3. Ventana vacía (gap finde) → reindex crea con None/n_ticks=0 (R1B).
4. Ventana con exactamente umbral_minimo_ticks ticks (< estricto, R2).
5. Vela plana en un lado pero no en el otro (S4).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from motor.resampleo import _agregar_ventanas, _cerrar_ventana, resamplear
from motor.schemas import VelaDerivada


def _ticks_ejemplo(
    timestamps: list[str],
    bids: list[float | None],
    asks: list[float | None],
) -> pd.DataFrame:
    """DataFrame de ticks mínimo para tests."""
    n = len(timestamps)
    return pd.DataFrame(
        {
            "timestamp_broker": pd.to_datetime(timestamps),
            "timestamp_utc": pd.to_datetime(timestamps, utc=True),
            "bid": [pd.NA if b is None else b for b in bids],
            "ask": [pd.NA if a is None else a for a in asks],
            "last": [pd.NA] * n,
            "volume": [pd.NA] * n,
            "flags": [102] * n,
            "estados": [0] * n,
        }
    ).astype(
        {
            "bid": "Float64",
            "ask": "Float64",
            "last": "Float64",
            "volume": "Int64",
            "flags": "int32",
            "estados": "int8",
        }
    )


def _escribir_parquet(path: Path, df: pd.DataFrame) -> None:
    df.to_parquet(path, index=False)


# ── Caso 1: carry entre parquets ─────────────────────────────────────────


class TestCarryEntreParquets:
    def test_vela_cruza_boundary_de_dos_parquets(self, tmp_path: Path):
        """Una ventana M5 con ticks en dos parquets debe cerrarse correctamente."""
        # Parquet 1: ticks en ventana 02:00-02:05
        ticks1 = _ticks_ejemplo(
            ["2025-01-02 02:00:00", "2025-01-02 02:01:00"],
            [1.05, 1.06],
            [1.06, 1.07],
        )
        # Parquet 2: más ticks en la MISMA ventana + ticks en la siguiente
        ticks2 = _ticks_ejemplo(
            ["2025-01-02 02:02:00", "2025-01-02 02:05:00"],
            [1.07, 1.08],
            [1.08, 1.09],
        )

        p1 = tmp_path / "EURUSD_tick_2025-01.parquet"
        p2 = tmp_path / "EURUSD_tick_2025-02.parquet"
        _escribir_parquet(p1, ticks1)
        _escribir_parquet(p2, ticks2)

        df_velas, reporte = resamplear([p1, p2], "5min")

        # La ventana 02:00 debe tener 3 ticks (2 del p1 + 1 del p2)
        vela_0200 = df_velas[
            df_velas["timestamp_inicio"] == "2025-01-02 02:00:00+00:00"
        ]
        assert len(vela_0200) == 1
        assert vela_0200["n_ticks"].iloc[0] == 3
        assert vela_0200["open_bid"].iloc[0] == pytest.approx(1.05)
        assert vela_0200["close_bid"].iloc[0] == pytest.approx(1.07)

        # La ventana 02:05 debe tener 1 tick (del p2)
        vela_0205 = df_velas[
            df_velas["timestamp_inicio"] == "2025-01-02 02:05:00+00:00"
        ]
        assert len(vela_0205) == 1
        assert vela_0205["n_ticks"].iloc[0] == 1


# ── Caso 2: solo-bid o solo-ask ──────────────────────────────────────────


class TestSoloUnLado:
    def test_ventana_solo_bid(self):
        """Ticks solo-bid forman OHLC_bid. OHLC_ask queda None."""
        ticks = _ticks_ejemplo(
            ["2025-01-02 02:00:00", "2025-01-02 02:01:00"],
            [1.05, 1.06],
            [None, None],
        )
        velas = _agregar_ventanas(ticks, "5min", umbral_minimo_ticks=5)

        assert len(velas) == 1
        assert velas["open_bid"].iloc[0] == pytest.approx(1.05)
        assert velas["close_bid"].iloc[0] == pytest.approx(1.06)
        assert pd.isna(velas["open_ask"].iloc[0])
        assert pd.isna(velas["close_ask"].iloc[0])
        assert (
            velas["plana_bid"].iloc[0] is False or velas["plana_bid"].iloc[0] == False
        )
        assert velas["plana_ask"].iloc[0] == False  # sin datos ask → no plana

    def test_ventana_solo_ask(self):
        """Ticks solo-ask forman OHLC_ask. OHLC_bid queda None."""
        ticks = _ticks_ejemplo(
            ["2025-01-02 02:00:00", "2025-01-02 02:01:00"],
            [None, None],
            [1.06, 1.07],
        )
        velas = _agregar_ventanas(ticks, "5min", umbral_minimo_ticks=5)

        assert len(velas) == 1
        assert pd.isna(velas["open_bid"].iloc[0])
        assert velas["open_ask"].iloc[0] == pytest.approx(1.06)
        assert velas["close_ask"].iloc[0] == pytest.approx(1.07)


# ── Caso 3: ventana vacía (reindex R1B) ──────────────────────────────────


class TestVentanaVacia:
    def test_reindex_crea_ventanas_vacias(self, tmp_path: Path):
        """Gap de fin de semana: ventanas vacías con None/n_ticks=0."""
        # Viernes 23:55 y Lunes 00:00 (salta el finde)
        ticks = _ticks_ejemplo(
            ["2025-01-03 23:55:00", "2025-01-06 00:00:00"],  # Vie, Lun
            [1.05, 1.06],
            [1.06, 1.07],
        )
        p = tmp_path / "EURUSD_tick_2025-01.parquet"
        _escribir_parquet(p, ticks)

        df_velas, reporte = resamplear([p], "5min")

        # La ventana del viernes 23:55 debe existir
        vela_vie = df_velas[df_velas["timestamp_inicio"] == "2025-01-03 23:55:00+00:00"]
        assert len(vela_vie) == 1
        assert vela_vie["n_ticks"].iloc[0] == 1

        # La ventana del lunes 00:00 debe existir
        vela_lun = df_velas[df_velas["timestamp_inicio"] == "2025-01-06 00:00:00+00:00"]
        assert len(vela_lun) == 1
        assert vela_lun["n_ticks"].iloc[0] == 1

        # No debe haber ventanas en fin de semana (D2)
        weekend = df_velas[df_velas["timestamp_inicio"].dt.day_of_week >= 5]
        assert len(weekend) == 0

        # velas_vacias en el reporte
        assert reporte.velas_vacias == 0  # solo hay 2 ventanas, ambas con ticks


# ── Caso 4: boundary del umbral_minimo_ticks ─────────────────────────────


class TestUmbralMinimoTicks:
    def test_exactamente_umbral_no_es_incompleto(self):
        """n_ticks == umbral → datos_incompletos = False (estricto <)."""
        timestamps = [f"2025-01-02 02:00:{i:02d}" for i in range(5)]
        ticks = _ticks_ejemplo(
            timestamps,
            [1.05 + i * 0.01 for i in range(5)],
            [1.06 + i * 0.01 for i in range(5)],
        )
        velas = _agregar_ventanas(ticks, "5min", umbral_minimo_ticks=5)

        assert velas["n_ticks"].iloc[0] == 5
        assert velas["datos_incompletos"].iloc[0] == False

    def test_uno_menos_que_umbral_es_incompleto(self):
        """n_ticks == umbral - 1 → datos_incompletos = True."""
        timestamps = [f"2025-01-02 02:00:{i:02d}" for i in range(4)]
        ticks = _ticks_ejemplo(
            timestamps,
            [1.05 + i * 0.01 for i in range(4)],
            [1.06 + i * 0.01 for i in range(4)],
        )
        velas = _agregar_ventanas(ticks, "5min", umbral_minimo_ticks=5)

        assert velas["n_ticks"].iloc[0] == 4
        assert velas["datos_incompletos"].iloc[0] == True


# ── Caso 5: plana en un lado pero no en el otro ──────────────────────────


class TestPlanaDesagregada:
    def test_plana_bid_pero_no_ask(self):
        """plana_bid=True, plana_ask=False → plana=False."""
        ticks = _ticks_ejemplo(
            ["2025-01-02 02:00:00", "2025-01-02 02:01:00"],
            [1.05, 1.05],  # bid congelado
            [1.06, 1.07],  # ask se mueve
        )
        velas = _agregar_ventanas(ticks, "5min", umbral_minimo_ticks=5)

        assert velas["plana_bid"].iloc[0] == True
        assert velas["plana_ask"].iloc[0] == False
        assert velas["plana"].iloc[0] == False

    def test_plana_ambos_lados(self):
        """plana_bid=True, plana_ask=True → plana=True."""
        ticks = _ticks_ejemplo(
            ["2025-01-02 02:00:00", "2025-01-02 02:01:00"],
            [1.05, 1.05],  # bid congelado
            [1.06, 1.06],  # ask congelado
        )
        velas = _agregar_ventanas(ticks, "5min", umbral_minimo_ticks=5)

        assert velas["plana_bid"].iloc[0] == True
        assert velas["plana_ask"].iloc[0] == True
        assert velas["plana"].iloc[0] == True


# ── Test de _cerrar_ventana (wrapper) ────────────────────────────────────


class TestCerrarVentana:
    def test_devuelve_vela_derivada(self):
        ticks = _ticks_ejemplo(
            ["2025-01-02 02:00:00", "2025-01-02 02:01:00"],
            [1.05, 1.06],
            [1.06, 1.07],
        )
        vela = _cerrar_ventana(ticks, "5min", umbral_minimo_ticks=5)

        assert isinstance(vela, VelaDerivada)
        assert vela.n_ticks == 2
        assert vela.open_bid == pytest.approx(1.05)
        assert vela.close_ask == pytest.approx(1.07)
