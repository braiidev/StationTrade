"""Ingesta: leer CSV crudo de ticks → DataFrames tipados.

Responsabilidad única: parsear fielmente. Sin limpiar, sin opinar.
Higiene es el próximo paso.

NOTE [D5 — no olvidar]:
    El FLAGS del broker es un bitmask de presencia de quotes (empírico):
        96 = sin bid ni ask
        98 = bid presente, ask ausente
       100 = ask presente, bid ausente
       102 = bid y ask presentes
    Ingesta NO valida flags↔presencia ni falla por mismatch.
    Esa auditoría pertenece a Higiene. Si el día de mañana aparece un
    flag inesperado (ej. bit de volumen), el test de consistencia en
    test_ingesta.py lo canta, pero el pipeline no se frena acá.

## Ingesta — invariantes (decidido 2026-12-30)

- [D1] Timestamps del broker YA son UTC. Solo tz_localize, sin offset ni IANA.
- [D2] bid/ask/last/volume vacíos → NA/None. Nunca 0.0 como sentinel.
- [D3] API primaria: Iterator[pd.DataFrame] en chunks. list[TickRaw] prohibido
       para archivos reales (49M filas).
- [D4] Orden temporal no-decreciente. Duplicados de timestamp son válidos.
- [D5] Ingesta NO valida flags↔presencia; audita Higiene.
       Flags observados: 96/98/100/102 (bitmask de presencia).
- [D6] Header exacto obligatorio; header-only → vacío; sin header → excepción.
- [D7] Línea corrupta o fecha inválida → fail fast inmediato.
- Formato: TSV, CRLF, UTF-8, YYYY.MM.DD + HH:MM:SS.mmm (ms siempre presentes).
- Archivo de referencia: 48.997.167 ticks, 6.930 ts duplicados (0.014%).
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime

import pandas as pd

from .schemas import ReporteOrden, TickRaw

# Columnas esperadas en el header, exactamente en este orden.
# Los nombres incluyen los ángulos <> tal cual vienen del export.
COLUMNAS_ESPERADAS: list[str] = [
    "<DATE>",
    "<TIME>",
    "<BID>",
    "<ASK>",
    "<LAST>",
    "<VOLUME>",
    "<FLAGS>",
]

_DTYPE = {
    "<BID>": "Float64",
    "<ASK>": "Float64",
    "<LAST>": "Float64",
    "<VOLUME>": "Int64",
    "<FLAGS>": "int32",
}

_TS_FORMAT = "%Y.%m.%d %H:%M:%S.%f"


def leer_csv_tick(
    path: str,
    chunksize: int = 250_000,
) -> Iterator[pd.DataFrame]:
    """Lee el CSV crudo en chunks. Yield DataFrames tipados.

    Cada chunk tiene columnas:
        timestamp_broker  datetime64[ns]       (naive, as-is)
        timestamp_utc     datetime64[ns, UTC]  (tz-aware)
        bid               Float64              (pd.NA si vacío)
        ask               Float64
        last              Float64
        volume            Int64
        flags             int32

    Fail fast:
    - Header no matchea COLUMNAS_ESPERADAS → ValueError.
    - Fecha/hora no parsea → ValueError.
    - Línea corrupta (nº de campos distinto) → ParserError de pandas.

    Archivo sin header → ValueError.
    Header-only → iterator vacío (0 yields).
    """
    reader = pd.read_csv(
        path,
        sep="\t",
        dtype=_DTYPE,
        chunksize=chunksize,
        na_values=[""],
        keep_default_na=True,
        on_bad_lines="error",
        # CRLF (^M$) lo maneja pandas nativo, sin configuración extra.
    )

    header_validado = False
    for chunk in reader:
        # Validar rheader en el primer chunk, incluso si está vacío
        if not header_validado:
            _validar_columnas(chunk)
            header_validado = True

        if len(chunk) == 0:
            continue

        yield _transformar_chunk(chunk)


def _validar_columnas(df: pd.DataFrame) -> None:
    """Fail fast si el header no es exactamente lo esperado."""
    if list(df.columns) != COLUMNAS_ESPERADAS:
        raise ValueError(
            f"Header inesperado.\n"
            f"  Esperado: {COLUMNAS_ESPERADAS}\n"
            f"  Recibido: {list(df.columns)}"
        )


def _transformar_chunk(chunk: pd.DataFrame) -> pd.DataFrame:
    """Combina DATE+TIME, localiza UTC, renombra columnas."""
    ts_str = chunk["<DATE>"] + " " + chunk["<TIME>"]
    ts_broker = pd.to_datetime(ts_str, format=_TS_FORMAT)

    return pd.DataFrame(
        {
            "timestamp_broker": ts_broker,
            "timestamp_utc": ts_broker.dt.tz_localize("UTC"),
            "bid": chunk["<BID>"],
            "ask": chunk["<ASK>"],
            "last": chunk["<LAST>"],
            "volume": chunk["<VOLUME>"],
            "flags": chunk["<FLAGS>"],
        }
    )


def iterar_ticks(path: str, chunksize: int = 250_000) -> Iterator[TickRaw]:
    """Wrapper fila-a-fila sobre leer_csv_tick. Para tests y consumo puntual.

    Mismo parser, no un segundo parser. Si cambia el formato,
    se toca leer_csv_tick y esto hereda el cambio.
    """
    for chunk in leer_csv_tick(path, chunksize):
        for row in chunk.itertuples(index=False):
            yield TickRaw(
                timestamp_broker=row.timestamp_broker.to_pydatetime(),
                timestamp_utc=row.timestamp_utc.to_pydatetime(),
                bid=None if pd.isna(row.bid) else float(row.bid),
                ask=None if pd.isna(row.ask) else float(row.ask),
                last=None if pd.isna(row.last) else float(row.last),
                volume=None if pd.isna(row.volume) else int(row.volume),
                flags=int(row.flags),
            )


def validar_orden_temporal(path: str, chunksize: int = 250_000) -> ReporteOrden:
    """Chequea timestamps en orden no-decreciente. No reordena.

    Duplicados (mismo timestamp) son válidos. Una inversión es señal de
    export roto → se reporta y se para. No se sigue con datos desordenados.

    Vectorizado dentro de cada chunk (no itera fila a fila).
    Solo compara el boundary entre chunks.
    """
    ts_anterior: datetime | None = None
    cantidad_total = 0
    duplicados_total = 0
    offset_global = 0

    for chunk in leer_csv_tick(path, chunksize):
        ts = chunk["timestamp_utc"]
        cantidad_total += len(ts)

        # Vectorizado dentro del chunk
        diffs = ts.diff()
        inversiones = diffs < pd.Timedelta(0)

        if inversiones.any():
            primer_idx_local = int(inversiones.values.argmax())
            return ReporteOrden(
                valido=False,
                cantidad=cantidad_total,
                primer_error_idx=offset_global + primer_idx_local,
                ts_anterior=ts.iloc[primer_idx_local - 1].to_pydatetime(),
                ts_actual=ts.iloc[primer_idx_local].to_pydatetime(),
                cantidad_duplicados=duplicados_total,
                mensaje=(
                    f"Inversión temporal en índice global "
                    f"{offset_global + primer_idx_local}"
                ),
            )

        duplicados_total += int((diffs == pd.Timedelta(0)).sum())

        # Boundary con el chunk anterior
        if ts_anterior is not None:
            first_ts = ts.iloc[0]
            if first_ts < ts_anterior:
                return ReporteOrden(
                    valido=False,
                    cantidad=cantidad_total,
                    primer_error_idx=offset_global,
                    ts_anterior=ts_anterior,
                    ts_actual=first_ts.to_pydatetime(),
                    cantidad_duplicados=duplicados_total,
                    mensaje=f"Inversión temporal en boundary del chunk (índice {offset_global})",
                )
            elif first_ts == ts_anterior:
                duplicados_total += 1

        ts_anterior = ts.iloc[-1].to_pydatetime()
        offset_global += len(ts)

    return ReporteOrden(
        valido=True,
        cantidad=cantidad_total,
        primer_error_idx=None,
        ts_anterior=ts_anterior,
        ts_actual=None,
        cantidad_duplicados=duplicados_total,
        mensaje=None,
    )
