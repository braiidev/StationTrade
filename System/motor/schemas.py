"""Contratos compartidos del pipeline.

Todo módulo del pipeline importa de acá. No definir lógica acá, solo tipos.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class TickRaw:
    """Un tick crudo, fiel al CSV. Sin limpiar, sin opinar.

    Invariantes:
    - timestamp_broker: naive, tal cual vino (ya es UTC según broker).
    - timestamp_utc: tz-aware UTC (tz_localize, no conversión).
    - bid/ask/last: None si el campo vino vacío. NUNCA 0.0 como sentinel.
    - volume: None si vacío. En FX/CFD suele ser siempre None.
    """

    timestamp_broker: datetime
    timestamp_utc: datetime
    bid: float | None
    ask: float | None
    last: float | None
    volume: int | None
    flags: int


@dataclass(frozen=True, slots=True)
class ReporteOrden:
    """Resultado de validar_orden_temporal.

    No corrige, no reordena. Solo reporta.
    """

    valido: bool
    cantidad: int
    primer_error_idx: int | None
    ts_anterior: datetime | None
    ts_actual: datetime | None
    cantidad_duplicados: int
    mensaje: str | None
