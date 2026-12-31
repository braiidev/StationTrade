"""Resampleo: derivar velas M5 desde ticks limpios.

Responsabilidad:
- Stream único sobre parquets mensuales en orden de nombre.
- Ventana [inicio, fin) con label = inicio (S1).
- OHLC bid + OHLC ask separados (S2c). Cada lado usa solo sus ticks.
- n_cambios_precio: ticks donde (bid, ask) cambió vs tick anterior (D1).
- plana_bid, plana_ask, plana (S4).
- datos_incompletos: n_ticks < umbral_minimo_ticks (R2, estricto).
- Reindex contra grilla de sesión Lun-Vie (R1B, D2).

Invariantes (S1-S5, R1B, R2, R3C):
- S1: Ventana [inicio, fin), label = inicio.
- S2c: OHLC bid y ask separados. Cada lado usa solo sus ticks.
- S3: Resuelto por S2c (ticks de un solo lado forman su OHLC independiente).
- S4: plana = plana_bid AND plana_ask. Flags desagregados visibles.
- S5: Sin columna volume.
- R1B: Grilla completa de sesión. Ventanas vacías → OHLC None, n_ticks=0.
- R2: datos_incompletos = n_ticks < umbral_minimo_ticks (estricto).
- R3C: agg nativo para OHLC + paso vectorizado para n_cambios_precio.
- D1: n_cambios_precio = ticks donde bid O ask cambió vs anterior.
- D2: Grilla excluye fines de semana (dayofweek < 5).
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .schemas import ReporteResampleo, VelaDerivada

# Orden de columnas del output (matchea VelaDerivada)
_COLUMN_ORDER = [
    "timestamp_inicio",
    "timestamp_fin",
    "open_bid",
    "high_bid",
    "low_bid",
    "close_bid",
    "open_ask",
    "high_ask",
    "low_ask",
    "close_ask",
    "n_ticks",
    "n_cambios_precio",
    "plana_bid",
    "plana_ask",
    "plana",
    "datos_incompletos",
]


def resamplear(
    parquets: list[Path],
    timeframe: str,
    umbral_minimo_ticks: int = 5,
) -> tuple[pd.DataFrame, ReporteResampleo]:
    """Stream único sobre parquets en orden. Deriva velas y reindexa grilla.

    Carry entre archivos: la última ventana de cada parquet puede estar
    incompleta (ticks del siguiente parquet pueden pertenecerle). Se lleva
    como carry y se cierra cuando llega el próximo chunk o al final.
    Mismo patrón que ts_anterior en Higiene, pero para ventana de vela.
    """
    if not parquets:
        raise ValueError("No se proporcionaron archivos parquet")
    for p in parquets:
        if not Path(p).exists():
            raise FileNotFoundError(f"Parquet no encontrado: {p}")

    all_velas: list[pd.DataFrame] = []
    carry_ticks: pd.DataFrame | None = None

    for parquet_path in sorted(parquets):
        chunk = pd.read_parquet(parquet_path)
        if len(chunk) == 0:
            continue

        # Prepend carry del archivo anterior
        if carry_ticks is not None:
            chunk = pd.concat([carry_ticks, chunk], ignore_index=True)

        # Asignar label de ventana (S1: floor al inicio)
        chunk["window_start"] = chunk["timestamp_utc"].dt.floor(timeframe)

        # Identificar ventanas completas (todas excepto la última)
        unique_windows = chunk["window_start"].unique()

        if len(unique_windows) > 1:
            last_window = unique_windows[-1]
            complete_mask = chunk["window_start"] != last_window
            complete_ticks = chunk[complete_mask]
            carry_ticks = chunk[~complete_mask].copy()

            if len(complete_ticks) > 0:
                velas_chunk = _agregar_ventanas(
                    complete_ticks, timeframe, umbral_minimo_ticks
                )
                all_velas.append(velas_chunk)
        else:
            # Una sola ventana en el chunk → carry completo
            carry_ticks = chunk.copy()

    # Cerrar la última ventana carried
    if carry_ticks is not None and len(carry_ticks) > 0:
        velas_final = _agregar_ventanas(carry_ticks, timeframe, umbral_minimo_ticks)
        all_velas.append(velas_final)

    # Concatenar todas las velas
    df_velas = pd.concat(all_velas, ignore_index=True)

    # Reindex contra grilla de sesión (R1B, D2)
    grid_start = df_velas["timestamp_inicio"].min()
    grid_end = df_velas["timestamp_inicio"].max()
    full_grid = pd.date_range(start=grid_start, end=grid_end, freq=timeframe, tz="UTC")
    full_grid = full_grid[full_grid.day_of_week < 5]  # D2: excluir finde

    df_velas = df_velas.set_index("timestamp_inicio").reindex(full_grid)
    df_velas.index.name = "timestamp_inicio"

    # Rellenar ventanas vacías (R1B)
    df_velas["n_ticks"] = df_velas["n_ticks"].fillna(0).astype(int)
    df_velas["n_cambios_precio"] = df_velas["n_cambios_precio"].fillna(0).astype(int)
    df_velas["plana_bid"] = df_velas["plana_bid"].fillna(False)
    df_velas["plana_ask"] = df_velas["plana_ask"].fillna(False)
    df_velas["plana"] = df_velas["plana"].fillna(False)
    # datos_incompletos se recalcula a partir de n_ticks (consistente con R2)
    df_velas["datos_incompletos"] = df_velas["n_ticks"] < umbral_minimo_ticks

    # timestamp_fin para todas las ventanas (incluidas vacías)
    df_velas["timestamp_fin"] = df_velas.index + pd.Timedelta(timeframe)

    # Reset index y ordenar columnas
    df_velas["timestamp_inicio"] = df_velas.index
    df_velas = df_velas.reset_index(drop=True)
    df_velas = df_velas[_COLUMN_ORDER]

    # ReporteResampleo
    total_velas = len(df_velas)
    velas_vacias = int((df_velas["n_ticks"] == 0).sum())
    velas_planas = int(df_velas["plana"].sum())
    velas_datos_incompletos = int(df_velas["datos_incompletos"].sum())

    reporte = ReporteResampleo(
        timeframe=timeframe,
        rango_fechas=(grid_start.to_pydatetime(), grid_end.to_pydatetime()),
        total_velas=total_velas,
        velas_vacias=velas_vacias,
        velas_planas=velas_planas,
        velas_datos_incompletos=velas_datos_incompletos,
        fecha_proceso=datetime.now(timezone.utc),
    )

    return df_velas, reporte


def _agregar_ventanas(
    ticks: pd.DataFrame,
    timeframe: str,
    umbral_minimo_ticks: int,
) -> pd.DataFrame:
    """Procesa ticks (pueden ser de múltiples ventanas) → DataFrame de velas.

    R3C: agg nativo para OHLC + paso vectorizado para n_cambios_precio.
    """
    # Asegurar orden temporal
    ticks = ticks.sort_values("timestamp_utc")

    # window_start si no está presente
    if "window_start" not in ticks.columns:
        ticks = ticks.copy()
        ticks["window_start"] = ticks["timestamp_utc"].dt.floor(timeframe)

    # OHLC vía agg nativo (R3C)
    agg_spec = {
        "bid": ["first", "max", "min", "last"],
        "ask": ["first", "max", "min", "last"],
    }
    velas = ticks.groupby("window_start").agg(agg_spec)
    velas.columns = [
        "open_bid",
        "high_bid",
        "low_bid",
        "close_bid",
        "open_ask",
        "high_ask",
        "low_ask",
        "close_ask",
    ]

    # n_ticks
    velas["n_ticks"] = ticks.groupby("window_start").size()

    # n_cambios_precio — paso vectorizado (R3C, D1)
    prev_bid = ticks.groupby("window_start")["bid"].shift(1)
    prev_ask = ticks.groupby("window_start")["ask"].shift(1)

    # bid/ask "igual al anterior" tratando NaN==NaN como igual
    bid_same = (ticks["bid"] == prev_bid) | (ticks["bid"].isna() & prev_bid.isna())
    ask_same = (ticks["ask"] == prev_ask) | (ticks["ask"].isna() & prev_ask.isna())
    changed = ~(bid_same & ask_same)

    # Excluir el primer tick de cada ventana (no tiene anterior)
    is_first = ticks.groupby("window_start").cumcount() == 0
    changed = changed & ~is_first

    velas["n_cambios_precio"] = changed.groupby(ticks["window_start"]).sum().astype(int)

    # timestamp_fin
    velas["timestamp_fin"] = velas.index + pd.Timedelta(timeframe)

    # plana_bid, plana_ask (S4)
    # Si open_bid es NaN (sin ticks bid), plana_bid = False.
    # Si open_bid no es NaN, high/low/close tampoco lo son (mismo grupo).
    velas["plana_bid"] = (
        velas["open_bid"].notna()
        & (velas["open_bid"] == velas["close_bid"])
        & (velas["high_bid"] == velas["low_bid"])
        & (velas["open_bid"] == velas["high_bid"])
    )
    velas["plana_ask"] = (
        velas["open_ask"].notna()
        & (velas["open_ask"] == velas["close_ask"])
        & (velas["high_ask"] == velas["low_ask"])
        & (velas["open_ask"] == velas["high_ask"])
    )
    velas["plana"] = velas["plana_bid"] & velas["plana_ask"]

    # datos_incompletos (R2, estricto)
    velas["datos_incompletos"] = velas["n_ticks"] < umbral_minimo_ticks

    # timestamp_inicio y orden de columnas
    velas["timestamp_inicio"] = velas.index
    velas = velas.reset_index(drop=True)
    velas = velas[_COLUMN_ORDER]

    return velas


def _cerrar_ventana(
    ticks_ventana: pd.DataFrame,
    timeframe: str,
    umbral_minimo_ticks: int,
) -> VelaDerivada:
    """Cierra una sola ventana → VelaDerivada. Wrapper sobre _agregar_ventanas."""
    velas_df = _agregar_ventanas(ticks_ventana, timeframe, umbral_minimo_ticks)
    if len(velas_df) != 1:
        raise ValueError(f"Esperaba 1 ventana, obtuve {len(velas_df)}")

    row = velas_df.iloc[0]
    return VelaDerivada(
        timestamp_inicio=row["timestamp_inicio"].to_pydatetime(),
        timestamp_fin=row["timestamp_fin"].to_pydatetime(),
        open_bid=None if pd.isna(row["open_bid"]) else float(row["open_bid"]),
        high_bid=None if pd.isna(row["high_bid"]) else float(row["high_bid"]),
        low_bid=None if pd.isna(row["low_bid"]) else float(row["low_bid"]),
        close_bid=None if pd.isna(row["close_bid"]) else float(row["close_bid"]),
        open_ask=None if pd.isna(row["open_ask"]) else float(row["open_ask"]),
        high_ask=None if pd.isna(row["high_ask"]) else float(row["high_ask"]),
        low_ask=None if pd.isna(row["low_ask"]) else float(row["low_ask"]),
        close_ask=None if pd.isna(row["close_ask"]) else float(row["close_ask"]),
        n_ticks=int(row["n_ticks"]),
        n_cambios_precio=int(row["n_cambios_precio"]),
        plana_bid=bool(row["plana_bid"]),
        plana_ask=bool(row["plana_ask"]),
        plana=bool(row["plana"]),
        datos_incompletos=bool(row["datos_incompletos"]),
    )
