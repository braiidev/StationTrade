"""Tests de hold-out.

Cubre el spec del ingeniero:
- Manifest inmutable (re-creación rechazada sin forzar).
- Corte alineado a frontera de vela (no parte velas, conserva el total).
- cargar_holdout cerrado → rechazo duro.
- abrir sin confirmación → rechaza; motivo vacío → rechaza.
- abrir dos veces → no-op (fecha_apertura no cambia).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from motor.holdout import (
    abrir_holdout,
    cargar_holdout,
    cargar_train,
    cargar_val,
    crear_manifest,
    leer_manifest,
)
from motor.schemas import HoldoutCerradoError, ManifestYaExiste

N_VELAS = 2000


def _velas_sinteticas(n: int) -> pd.DataFrame:
    idx = pd.date_range("2025-01-06", periods=n, freq="5min", tz="UTC")
    return pd.DataFrame(
        {
            "timestamp_inicio": idx,
            "timestamp_fin": idx + pd.Timedelta("5min"),
            "open_bid": 1.0 + (idx.minute * 0.0001),
            "high_bid": 1.001,
            "low_bid": 0.999,
            "close_bid": 1.0,
            "open_ask": 1.0001,
            "high_ask": 1.0011,
            "low_ask": 0.9991,
            "close_ask": 1.0001,
            "n_ticks": 10,
            "n_cambios_precio": 5,
            "plana_bid": False,
            "plana_ask": False,
            "plana": False,
            "datos_incompletos": False,
        }
    )


@pytest.fixture
def velas_fuente(tmp_path: Path) -> Path:
    p = tmp_path / "velas.parquet"
    _velas_sinteticas(N_VELAS).to_parquet(p, index=False)
    return p


@pytest.fixture
def manifest(velas_fuente: Path, tmp_path: Path):
    return crear_manifest(
        velas_fuente,
        datos_dir=tmp_path / "datos",
        splits_dir=tmp_path / "splits",
    )


class TestInmutabilidad:
    def test_segundo_crear_manifest_rechaza(self, velas_fuente: Path, tmp_path: Path):
        crear_manifest(
            velas_fuente, datos_dir=tmp_path / "datos", splits_dir=tmp_path / "splits"
        )
        with pytest.raises(ManifestYaExiste):
            crear_manifest(
                velas_fuente,
                datos_dir=tmp_path / "datos",
                splits_dir=tmp_path / "splits",
            )

    def test_forzar_nuevo_permite_recrear(self, velas_fuente: Path, tmp_path: Path):
        crear_manifest(
            velas_fuente, datos_dir=tmp_path / "datos", splits_dir=tmp_path / "splits"
        )
        m2 = crear_manifest(
            velas_fuente,
            datos_dir=tmp_path / "datos",
            splits_dir=tmp_path / "splits",
            forzar_nuevo=True,
        )
        assert m2.holdout.n_velas > 0


class TestCorte:
    def test_corte_no_parte_velas_y_conserva_total(self, manifest):
        assert manifest.train.fin_utc == manifest.val.inicio_utc
        assert manifest.val.fin_utc == manifest.holdout.inicio_utc
        assert (
            manifest.train.n_velas + manifest.val.n_velas + manifest.holdout.n_velas
            == N_VELAS
        )

    def test_franchas_de_parquet_coinciden_con_manifest(self, manifest):
        train = cargar_train(manifest)
        val = cargar_val(manifest)
        assert train["timestamp_inicio"].iloc[0] == manifest.train.inicio_utc
        assert train["timestamp_inicio"].iloc[-1] < manifest.train.fin_utc
        assert val["timestamp_inicio"].iloc[0] == manifest.val.inicio_utc

    def test_proporciones(self, manifest):
        n_holdout_esperado = round(N_VELAS * 0.25)
        assert abs(manifest.holdout.n_velas - n_holdout_esperado) <= 1
        n_resto = N_VELAS - manifest.holdout.n_velas
        n_val_esperado = round(n_resto * 0.20)
        assert abs(manifest.val.n_velas - n_val_esperado) <= 1


class TestRechazoDuro:
    def test_cargar_holdout_cerrado_explota(self, manifest):
        with pytest.raises(HoldoutCerradoError):
            cargar_holdout(manifest)

    def test_train_y_val_cargan_sin_restriccion(self, manifest):
        assert len(cargar_train(manifest)) > 0
        assert len(cargar_val(manifest)) > 0


class TestApertura:
    def test_abrir_sin_confirmacion_explota(self, manifest):
        with pytest.raises(ValueError, match="confirmacion_usuario"):
            abrir_holdout(manifest, "motivo válido", confirmacion_usuario=False)

    def test_abrir_con_motivo_vacio_explota(self, manifest):
        with pytest.raises(ValueError, match="motivo"):
            abrir_holdout(manifest, "   ", confirmacion_usuario=True)

    def test_abrir_persiste_y_segunda_apertura_es_noop(self, manifest):
        m1 = abrir_holdout(manifest, "Prueba 10 aprobada v3", confirmacion_usuario=True)
        assert m1.holdout.abierto is True
        assert m1.holdout.motivo_apertura == "Prueba 10 aprobada v3"
        assert m1.holdout.fecha_apertura is not None

        # Persistió en disco
        releido = leer_manifest(manifest.split_id, manifest.ruta.parent)
        assert releido.holdout.abierto is True

        # No-op: segunda apertura no cambia la fecha
        m2 = abrir_holdout(m1, "otro motivo", confirmacion_usuario=True)
        assert m2.holdout.fecha_apertura == m1.holdout.fecha_apertura
        assert m2.holdout.motivo_apertura == "Prueba 10 aprobada v3"

    def test_tras_abrir_se_puede_cargar(self, manifest):
        m = abrir_holdout(manifest, "smoke test", confirmacion_usuario=True)
        assert len(cargar_holdout(m)) == manifest.holdout.n_velas
