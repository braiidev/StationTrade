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


# ── Higiene ──────────────────────────────────────────────────────────────

# Bitmask de estados (columna int8 en DataFrame)
# bit 0 (1) = bid_faltante
# bit 1 (2) = ask_faltante
# bit 2 (4) = duplicado
# bit 3 (8) = fuera_de_sesion
# AMBOS_FALTANTES = 3 (derivado, no bit propio)
# VÁLIDO = estados == 0
ESTADO_BID_FALTANTE = 1
ESTADO_ASK_FALTANTE = 2
ESTADO_DUPLICADO = 4
ESTADO_FUERA_DE_SESION = 8
ESTADO_AMBOS_FALTANTES = 3  # 1 | 2


@dataclass(frozen=True, slots=True)
class Hueco:
    """Gap entre ticks consecutivos que supera el umbral."""

    inicio_utc: datetime
    fin_utc: datetime
    duracion_segundos: float


@dataclass(frozen=True, slots=True)
class ReporteHigiene:
    """Resultado de aplicar_higiene.

    Invariantes:
    - conteo_por_estado: dict con claves int (bitmask), NO enum.
    - conteo incluye TODOS los ticks procesados, incluso los descartados.
    - descartados_sin_quotes: ticks con flags & 6 == 0 (sin bid ni ask).
    - huecos_detectados: gaps > umbral_huecos_seg dentro de sesión.
    """

    rango_fechas: tuple[datetime, datetime]
    total_ticks: int
    descartados_sin_quotes: int
    conteo_por_estado: dict[int, int]
    huecos_detectados: list[Hueco]
    fecha_proceso: datetime


@dataclass(frozen=True, slots=True)
class VelaDerivada:
    timestamp_inicio: datetime  # tz-aware UTC, inicio de la ventana (ej: 02:00:00)
    timestamp_fin: datetime  # tz-aware UTC, fin de la ventana (ej: 02:05:00)
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    volume: int | None  # Suma de volumes de los ticks (si existen)
    n_ticks: int  # Cantidad de ticks que componen la vela
    n_cambios_precio: int  # Cuántos ticks tuvieron precio distinto al anterior
    estados_vela: int  # Bitmask: bit0=plana, bit1=datos_incompletos


# ── Resampleo ────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class VelaDerivada:
    """Una vela M5 derivada de ticks limpios.

    Invariantes (S1-S5, R2):
    - timestamp_inicio: UTC, inicio de ventana [inicio, fin) (S1).
    - timestamp_fin: UTC, fin de ventana (exclusivo).
    - OHLC bid y ask separados (S2c). Cada lado usa solo sus ticks.
    - plana_bid/plana_ask: OHLC del lado correspondiente congelado.
    - plana: plana_bid AND plana_ask (S4).
    - datos_incompletos: n_ticks < umbral_minimo_ticks (R2, estricto).
    """

    timestamp_inicio: datetime
    timestamp_fin: datetime
    open_bid: float | None
    high_bid: float | None
    low_bid: float | None
    close_bid: float | None
    open_ask: float | None
    high_ask: float | None
    low_ask: float | None
    close_ask: float | None
    n_ticks: int
    n_cambios_precio: int
    plana_bid: bool
    plana_ask: bool
    plana: bool
    datos_incompletos: bool


@dataclass(frozen=True, slots=True)
class ReporteResampleo:
    """Resultado de resamplear.

    velas_vacias: ventanas con n_ticks == 0 (reindex R1B).
    velas_datos_incompletos: ventanas con datos_incompletos == True
        (incluye velas_vacias como subconjunto).
    """

    timeframe: str
    rango_fechas: tuple[datetime, datetime]
    total_velas: int
    velas_vacias: int
    velas_planas: int
    velas_datos_incompletos: int
    fecha_proceso: datetime


# ── Hold-out ─────────────────────────────────────────────────────────────


class HoldoutCerradoError(Exception):
    """Intento de cargar el holdout sin apertura explícita previa."""


class ManifestYaExiste(Exception):
    """crear_manifest sobre un dataset que ya tiene manifiesto (usar forzar_nuevo)."""


@dataclass(frozen=True, slots=True)
class Segmento:
    """Rango [inicio_utc, fin_utc) — fin es frontera exclusiva de vela cerrada."""

    inicio_utc: datetime
    fin_utc: datetime
    archivo: str
    n_velas: int


@dataclass(frozen=True, slots=True)
class SegmentoHoldout:
    inicio_utc: datetime
    fin_utc: datetime
    archivo: str
    n_velas: int
    abierto: bool = False  # irreversible una vez True
    fecha_apertura: datetime | None = None
    motivo_apertura: str | None = None


@dataclass(frozen=True, slots=True)
class SplitManifest:
    """Inmutable en memoria: la única escritura legítima es abrir_holdout()."""

    split_id: str
    fecha_creacion: datetime
    dataset_fuente: str  # sha256 del parquet fuente (trazabilidad)
    velas_fuente: str  # path fuente usado en la creación
    train: Segmento
    val: Segmento
    holdout: SegmentoHoldout
    notas_regimen: str
    ruta: Path  # dónde vive el JSON (para persistir apertura)


# ── Normalizador ─────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class OperacionBacktest:
    """Output del Simulador, input del Normalizador.

    N1=b: todo lo que requiere conocimiento de mercado (pip_size, dirección,
    precios) ya fue resuelto por el Simulador. El Normalizador recibe pips
    con signo y R inicial, no precios crudos.
    """

    operacion_id: str
    estrategia_id: str
    version_reglas: int
    timestamp_entrada: datetime
    timestamp_salida: datetime
    resultado_bruto_pips: float  # con signo, calculado por el Simulador
    riesgo_inicial_1R: float  # en pips
    costes_pips: float  # perfil_costes ya aplicado upstream (N2)


@dataclass(frozen=True, slots=True)
class OperacionNormalizada:
    operacion_id: str
    estrategia_id: str
    version_reglas: int
    resultado_bruto_pips: float
    resultado_en_R: float
    costes_aplicados_pips: float


@dataclass(frozen=True, slots=True)
class ReporteNormalizador:
    operaciones_totales: int  # total en el lote de entrada
    operaciones_validas: int  # usadas para estadísticas (n para esperanza/desviación)
    operaciones_rechazadas: int  # descartadas
    esperanza_en_R: float | None
    desviacion_en_R: float | None
    advertencias: list[str]
