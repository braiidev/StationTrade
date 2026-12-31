"""Higiene: limpiar ticks crudos → ticks limpios + reporte.

Responsabilidad:
- Marcar estados (bid/ask faltantes, duplicados, fuera de sesión).
- Detectar huecos (gaps > umbral dentro de sesión).
- Descartar ticks sin quotes (flags & 6 == 0) del output, pero contarlos.
- Materializar a parquet mensual.

Invariantes (D1-D7 + H1-H5):
- D1: Timestamps ya son UTC, solo tz_localize.
- D2: Vacíos → NA/None, nunca 0.0.
- D3: DataFrame→DataFrame, chunks tipados.
- D4: Orden no-decreciente, duplicados válidos.
- D5: Presencia de quotes = SOLO bits bajos (flags & 2, flags & 4).
- D6: Header exacto obligatorio.
- D7: Fail fast en línea corrupta.
- H1: Descartar ticks sin quotes del output, conteo preservado en reporte.
- H2: Materializar parquet mensual en datos/limpios/.
- H3: Estados como bitmask int8, no lista de enums.
- H4: Huecos sobre todos los ticks (no solo válidos).
- H5: Calendario Lun 00:00 → Vie 23:59 continuo, corte = finde.
- umbral_huecos_seg = 30 (p99.99 de distribución real).
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .schemas import (
    ESTADO_AMBOS_FALTANTES,
    ESTADO_ASK_FALTANTE,
    ESTADO_BID_FALTANTE,
    ESTADO_DUPLICADO,
    ESTADO_FUERA_DE_SESION,
    Hueco,
    ReporteHigiene,
)

# Umbral derivado de diagnóstico: p99.99 de gaps intradía = 32.5s
UMBRAL_HUECOS_SEG = 30

# Calendario FX: Lun 00:00 → Vie 23:59 continuo, corte = finde
DIAS_SESION = {0, 1, 2, 3, 4}  # Lun=0, ..., Vie=4

BROKER_BIT_BID = 2  # bit 1 del broker = bid presente
BROKER_BIT_ASK = 4  # bit 2 del broker = ask presente


def marcar_presencia(chunk: pd.DataFrame) -> pd.Series:
    """Marca bid/ask faltantes según bits bajos de flags.

    Regla (D5): presencia = SOLO bits bajos (flags & 2 = bid, flags & 4 = ask).
    Los bits altos son metadata de sesión, no se usan para filtrar.
    """
    flags = chunk["flags"]
    bid_faltante = (flags & BROKER_BIT_BID) == 0
    ask_faltante = (flags & BROKER_BIT_ASK) == 0

    estados = pd.Series(0, index=chunk.index, dtype="int8")
    estados[bid_faltante] |= ESTADO_BID_FALTANTE
    estados[ask_faltante] |= ESTADO_ASK_FALTANTE
    return estados


def marcar_duplicados(
    chunk: pd.DataFrame, ts_anterior: datetime | None
) -> tuple[pd.Series, datetime]:
    """Marca duplicados de timestamp (mismo ts exacto).

    Duplicados son válidos (D4), solo se marcan.
    Devuelve el último timestamp del chunk para boundary con el siguiente.
    """
    ts = chunk["timestamp_utc"]
    duplicado = ts.duplicated(
        keep=False
    )  # marca todos los duplicados, no solo el segundo

    if ts_anterior is not None and len(ts) > 0:
        if ts.iloc[0] == ts_anterior:
            duplicado.iloc[0] = True

    estados = pd.Series(0, index=chunk.index, dtype="int8")
    estados[duplicado] |= ESTADO_DUPLICADO

    return estados, ts.iloc[-1].to_pydatetime() if len(ts) > 0 else ts_anterior


def marcar_fuera_de_sesion(chunk: pd.DataFrame) -> pd.Series:
    """Marca ticks fuera de sesión (Sáb/Dom).

    Calendario (H5): Lun 00:00 → Vie 23:59 continuo.
    Con estos datos, nunca se activa (el broker corta el feed el finde).
    Defensivo a futuro.
    """
    dow = chunk["timestamp_utc"].dt.day_of_week
    fuera = ~dow.isin(DIAS_SESION)

    estados = pd.Series(0, index=chunk.index, dtype="int8")
    estados[fuera] |= ESTADO_FUERA_DE_SESION
    return estados


def detectar_huecos(
    chunk: pd.DataFrame, ts_anterior: datetime | None
) -> tuple[list[Hueco], datetime]:
    """Detecta gaps > umbral entre ticks consecutivos.

    H4: sobre todos los ticks (no solo válidos), porque sequías de quotes
    son condición de mercado, no defecto de datos.
    Devuelve el último timestamp para boundary con el siguiente chunk.
    """
    ts = chunk["timestamp_utc"]
    if len(ts) == 0:
        return [], ts_anterior

    gaps = ts.diff()
    if ts_anterior is not None:
        gaps.iloc[0] = ts.iloc[0] - ts_anterior

    huecos = []
    mask = gaps.dt.total_seconds() > UMBRAL_HUECOS_SEG

    # Iterar sobre posiciones, no indices
    for pos in range(len(ts)):
        if mask.iloc[pos]:
            if pos > 0:
                inicio_utc = ts.iloc[pos - 1].to_pydatetime()
            elif ts_anterior is not None:
                inicio_utc = ts_anterior
            else:
                continue  # primer tick del archivo, no hay gap real

            huecos.append(
                Hueco(
                    inicio_utc=inicio_utc,
                    fin_utc=ts.iloc[pos].to_pydatetime(),
                    duracion_segundos=float(gaps.iloc[pos].total_seconds()),
                )
            )

    return huecos, ts.iloc[-1].to_pydatetime()


def aplicar_higiene(
    chunks: Iterator[pd.DataFrame],
    output_dir: Path,
    simbolo: str = "EURUSD",
) -> ReporteHigiene:
    """Orquesta higiene: marca estados, detecta huecos, escribe parquet.

    H1: Descarta ticks sin quotes (flags & 6 == 0) del output, pero los cuenta.
    H2: Materializa parquet mensual en output_dir.
    H3: Estados como bitmask int8.

    Devuelve ReporteHigiene con conteo de TODOS los ticks procesados.
    """
    output_dir.mkdir(parents=True, exist_ok=True)

    ts_anterior: datetime | None = None
    total_ticks = 0
    descartados_sin_quotes = 0
    conteo_por_estado: dict[int, int] = {}
    huecos_detectados: list[Hueco] = []
    primer_ts: datetime | None = None
    ultimo_ts: datetime | None = None

    # Buffer para el mes actual (no todo el año)
    mes_actual: str | None = None
    chunks_mes_actual: list[pd.DataFrame] = []

    for chunk in chunks:
        if len(chunk) == 0:
            continue

        # Marcar estados
        estados = marcar_presencia(chunk)
        est_dup, ts_anterior = marcar_duplicados(chunk, ts_anterior)
        estados |= est_dup
        est_fuera = marcar_fuera_de_sesion(chunk)
        estados |= est_fuera

        # Detectar huecos
        huecos_chunk, ts_anterior = detectar_huecos(chunk, ts_anterior)
        huecos_detectados.extend(huecos_chunk)

        # Contar estados
        for est, count in estados.value_counts().items():
            conteo_por_estado[int(est)] = conteo_por_estado.get(int(est), 0) + int(
                count
            )

        # Contar descartados (sin quotes)
        sin_quotes = (chunk["flags"] & 6) == 0
        descartados_sin_quotes += int(sin_quotes.sum())

        # Filtrar descartados
        chunk_limpio = chunk[~sin_quotes].copy()
        chunk_limpio["estados"] = estados[~sin_quotes]

        # Rango de fechas
        if primer_ts is None:
            primer_ts = chunk["timestamp_utc"].iloc[0].to_pydatetime()
        ultimo_ts = chunk["timestamp_utc"].iloc[-1].to_pydatetime()
        total_ticks += len(chunk)

        # Procesar chunks limpios por mes
        if len(chunk_limpio) > 0:
            # FIX [A]: partir por mes ANTES de bufferizar.
            # Bug original: el chunk se etiquetaba con el mes de su primera
            # fila, y un chunk que cruzaba el boundary (vie 31/ene → lun 3/feb)
            # archivaba febrero dentro del parquet de enero.
            # Z1: la Serie de mes es externa al groupby, nunca entra al
            # DataFrame — no hay columna que dropear.
            mes_por_fila = chunk_limpio["timestamp_utc"].dt.strftime("%Y-%m")
            for mes_sub, sub_df in chunk_limpio.groupby(mes_por_fila, sort=True):
                if mes_actual is not None and mes_sub != mes_actual:
                    _escribir_parquet_mes(
                        simbolo, mes_actual, chunks_mes_actual, output_dir
                    )
                    chunks_mes_actual = []
                mes_actual = mes_sub
                chunks_mes_actual.append(sub_df)

    # Flushear el último mes
    if mes_actual is not None and chunks_mes_actual:
        _escribir_parquet_mes(simbolo, mes_actual, chunks_mes_actual, output_dir)

    return ReporteHigiene(
        rango_fechas=(primer_ts, ultimo_ts)
        if primer_ts and ultimo_ts
        else (None, None),
        total_ticks=total_ticks,
        descartados_sin_quotes=descartados_sin_quotes,
        conteo_por_estado=conteo_por_estado,
        huecos_detectados=huecos_detectados,
        fecha_proceso=datetime.now(timezone.utc),
    )


def _escribir_parquet_mes(
    simbolo: str,
    mes: str,
    chunks: list[pd.DataFrame],
    output_dir: Path,
) -> None:
    """Escribe un mes completo a parquet y libera memoria.

    FIX [Y]: validación de uniformidad EN MEMORIA antes de escribir.
    Si el día de mañana vuelve a colarse un mes ajeno, explota acá,
    no lo descubre alguien leyendo un smoke test a mano.
    """
    if not chunks:
        return
    df_completo = pd.concat(chunks, ignore_index=True)

    meses_presentes = df_completo["timestamp_utc"].dt.strftime("%Y-%m").unique()
    if len(meses_presentes) != 1 or meses_presentes[0] != mes:
        raise ValueError(
            f"Parquet {simbolo}_tick_{mes} contaminado: "
            f"contiene meses {list(meses_presentes)}. "
            f"Contrato H2 violado — revisar lógica de partición."
        )

    path_parquet = output_dir / f"{simbolo}_tick_{mes}.parquet"
    df_completo.to_parquet(path_parquet, index=False)
