"""Hold-out: split cronológico, físico e inmutable de velas.

Decisiones cerradas (HD1-HD5 + spec del ingeniero):
- HD1: holdout = último 25% (3 meses). Estacionalidad documentada en notas_regimen.
- HD2: el % se usa UNA vez para calcular la fecha; después queda fija en el manifiesto.
- HD3: corte sobre velas ya resampleadas, alineado a timestamp_inicio. Nunca mitad de vela.
- HD4: train/val/holdout (val para tuning, holdout intacto).
- HD5: separación física — cada segmento en su carpeta; cargar_train/cargar_val
       no contienen ni el path ni el import de holdout/.
- Split por conteo de velas (no por tiempo): determinístico y reproducible.
- split_id = split_<sha256(fuente)[:12]> — determinístico por dataset.
- Re-creación rechazada por default (ManifestYaExiste); forzar_nuevo sobreescribe.
- abrir_holdout: confirmación explícita obligatoria, motivo no vacío,
  no-op si ya estaba abierto (nunca se re-abre ni se cierra de nuevo).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .schemas import (
    HoldoutCerradoError,
    ManifestYaExiste,
    Segmento,
    SegmentoHoldout,
    SplitManifest,
)

_COL_TS = "timestamp_inicio"


# ── Manifiesto: creación y persistencia ─────────────────────────────────


def crear_manifest(
    velas_fuente: Path,
    proporcion_holdout: float = 0.25,
    proporcion_val_sobre_resto: float = 0.20,
    datos_dir: Path = Path("datos"),
    splits_dir: Path = Path("datos/splits"),
    forzar_nuevo: bool = False,
) -> SplitManifest:
    """Corta velas en train/val/holdout, escribe parquets físicos + manifiesto.

    Irreversible por default: segundo llamado sobre el mismo dataset → ManifestYaExiste.
    """
    if not 0 < proporcion_holdout < 1:
        raise ValueError(f"proporcion_holdout fuera de (0,1): {proporcion_holdout}")
    if not 0 < proporcion_val_sobre_resto < 1:
        raise ValueError(
            f"proporcion_val_sobre_resto fuera de (0,1): {proporcion_val_sobre_resto}"
        )

    velas_fuente = Path(velas_fuente)
    if not velas_fuente.exists():
        raise FileNotFoundError(f"Velas fuente no encontradas: {velas_fuente}")

    hash_fuente = _sha256_archivo(velas_fuente)
    split_id = f"split_{hash_fuente[:12]}"

    splits_dir = Path(splits_dir)
    splits_dir.mkdir(parents=True, exist_ok=True)
    ruta_manifest = splits_dir / f"{split_id}.json"

    if ruta_manifest.exists() and not forzar_nuevo:
        raise ManifestYaExiste(
            f"Ya existe manifiesto para este dataset: {ruta_manifest}. "
            f"Re-creación explícita requiere forzar_nuevo=True."
        )

    df = pd.read_parquet(velas_fuente)
    if not df[_COL_TS].is_monotonic_increasing:
        raise ValueError("Las velas fuente no están ordenadas por timestamp_inicio")

    n_total = len(df)
    n_holdout = round(n_total * proporcion_holdout)
    idx_holdout = n_total - n_holdout
    n_resto = idx_holdout
    n_val = round(n_resto * proporcion_val_sobre_resto)
    idx_val = n_resto - n_val

    train_df, val_df, holdout_df = (
        df.iloc[:idx_val],
        df.iloc[idx_val:idx_holdout],
        df.iloc[idx_holdout:],
    )

    datos_dir = Path(datos_dir)
    segmentos = {
        "train": train_df,
        "val": val_df,
        "holdout": holdout_df,
    }
    archivos: dict[str, str] = {}
    for nombre, seg_df in segmentos.items():
        carpeta = datos_dir / nombre
        carpeta.mkdir(parents=True, exist_ok=True)
        archivo = carpeta / f"{split_id}.parquet"
        seg_df.to_parquet(archivo, index=False)
        archivos[nombre] = str(archivo)

    ts = df[_COL_TS]
    ts_fin_ultima = df["timestamp_fin"].iloc[-1]

    train_seg = Segmento(
        inicio_utc=ts.iloc[0].to_pydatetime(),
        fin_utc=ts.iloc[idx_val].to_pydatetime(),
        archivo=archivos["train"],
        n_velas=len(train_df),
    )
    val_seg = Segmento(
        inicio_utc=ts.iloc[idx_val].to_pydatetime(),
        fin_utc=ts.iloc[idx_holdout].to_pydatetime(),
        archivo=archivos["val"],
        n_velas=len(val_df),
    )
    holdout_seg = SegmentoHoldout(
        inicio_utc=ts.iloc[idx_holdout].to_pydatetime(),
        fin_utc=ts_fin_ultima.to_pydatetime(),
        archivo=archivos["holdout"],
        n_velas=len(holdout_df),
    )

    manifest = SplitManifest(
        split_id=split_id,
        fecha_creacion=datetime.now(timezone.utc),
        dataset_fuente=hash_fuente,
        velas_fuente=str(velas_fuente),
        train=train_seg,
        val=val_seg,
        holdout=holdout_seg,
        notas_regimen=_generar_notas_regimen(holdout_seg),
        ruta=ruta_manifest,
    )
    _persistir(manifest)
    return manifest


_MESES = [
    "Ene",
    "Feb",
    "Mar",
    "Abr",
    "May",
    "Jun",
    "Jul",
    "Ago",
    "Sep",
    "Oct",
    "Nov",
    "Dic",
]


def _generar_notas_regimen(holdout: SegmentoHoldout) -> str:
    """HD1: documenta la estacionalidad del rango de holdout."""
    # meses cubiertos entre inicio y fin (robusto a salto de año)
    cursor = holdout.inicio_utc.replace(day=1)
    meses: set[int] = set()
    while cursor <= holdout.fin_utc:
        meses.add(cursor.month)
        cursor = (cursor.replace(day=28) + pd.Timedelta(days=4)).replace(day=1)

    lista = ", ".join(f"{m:02d}" for m in sorted(meses))
    arranque = f"{holdout.inicio_utc.day:02d}-{_MESES[holdout.inicio_utc.month - 1]}"
    nota = f"Holdout arranca {arranque}, cubre mayormente meses [{lista}]."
    if 11 in meses or 12 in meses:
        nota += (
            " ADVERTENCIA: incluye Q4 (Thanksgiving, baja liquidez navideña, "
            "spreads anchos de fin de año). Interpretar métricas con esa estacionalidad."
        )
    return nota


def _sha256_archivo(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


# ── Serialización JSON ───────────────────────────────────────────────────


def _a_dict(m: SplitManifest) -> dict:
    return {
        "split_id": m.split_id,
        "fecha_creacion": m.fecha_creacion.isoformat(),
        "dataset_fuente": m.dataset_fuente,
        "velas_fuente": m.velas_fuente,
        "train": {
            "inicio_utc": m.train.inicio_utc.isoformat(),
            "fin_utc": m.train.fin_utc.isoformat(),
            "archivo": m.train.archivo,
            "n_velas": m.train.n_velas,
        },
        "val": {
            "inicio_utc": m.val.inicio_utc.isoformat(),
            "fin_utc": m.val.fin_utc.isoformat(),
            "archivo": m.val.archivo,
            "n_velas": m.val.n_velas,
        },
        "holdout": {
            "inicio_utc": m.holdout.inicio_utc.isoformat(),
            "fin_utc": m.holdout.fin_utc.isoformat(),
            "archivo": m.holdout.archivo,
            "n_velas": m.holdout.n_velas,
            "abierto": m.holdout.abierto,
            "fecha_apertura": m.holdout.fecha_apertura.isoformat()
            if m.holdout.fecha_apertura
            else None,
            "motivo_apertura": m.holdout.motivo_apertura,
        },
        "notas_regimen": m.notas_regimen,
    }


def _de_dict(d: dict, ruta: Path) -> SplitManifest:
    return SplitManifest(
        split_id=d["split_id"],
        fecha_creacion=datetime.fromisoformat(d["fecha_creacion"]),
        dataset_fuente=d["dataset_fuente"],
        velas_fuente=d["velas_fuente"],
        train=Segmento(
            inicio_utc=datetime.fromisoformat(d["train"]["inicio_utc"]),
            fin_utc=datetime.fromisoformat(d["train"]["fin_utc"]),
            archivo=d["train"]["archivo"],
            n_velas=d["train"]["n_velas"],
        ),
        val=Segmento(
            inicio_utc=datetime.fromisoformat(d["val"]["inicio_utc"]),
            fin_utc=datetime.fromisoformat(d["val"]["fin_utc"]),
            archivo=d["val"]["archivo"],
            n_velas=d["val"]["n_velas"],
        ),
        holdout=SegmentoHoldout(
            inicio_utc=datetime.fromisoformat(d["holdout"]["inicio_utc"]),
            fin_utc=datetime.fromisoformat(d["holdout"]["fin_utc"]),
            archivo=d["holdout"]["archivo"],
            n_velas=d["holdout"]["n_velas"],
            abierto=d["holdout"]["abierto"],
            fecha_apertura=(
                datetime.fromisoformat(d["holdout"]["fecha_apertura"])
                if d["holdout"]["fecha_apertura"]
                else None
            ),
            motivo_apertura=d["holdout"]["motivo_apertura"],
        ),
        notas_regimen=d["notas_regimen"],
        ruta=ruta,
    )


def _persistir(manifest: SplitManifest) -> None:
    manifest.ruta.write_text(json.dumps(_a_dict(manifest), indent=2), encoding="utf-8")


def leer_manifest(
    split_id: str, splits_dir: Path = Path("datos/splits")
) -> SplitManifest:
    ruta = Path(splits_dir) / f"{split_id}.json"
    if not ruta.exists():
        raise FileNotFoundError(f"Manifiesto no encontrado: {ruta}")
    return _de_dict(json.loads(ruta.read_text(encoding="utf-8")), ruta)


# ── Apertura: única vía legítima para tocar el holdout ──────────────────


def abrir_holdout(
    manifest: SplitManifest,
    motivo: str,
    confirmacion_usuario: bool,
) -> SplitManifest:
    """Rechaza sin confirmación explícita. No-op si ya estaba abierto (irreversible)."""
    if confirmacion_usuario is not True:
        raise ValueError(
            "Abrir el holdout exige confirmacion_usuario=True explícito. "
            "No hay bypass silencioso."
        )
    if not motivo or not motivo.strip():
        raise ValueError(
            "El motivo de apertura no puede ser vacío: es trazabilidad obligatoria."
        )

    if manifest.holdout.abierto:
        return manifest  # no-op: nunca se re-abre ni se vuelve a cerrar

    nuevo_holdout = replace(
        manifest.holdout,
        abierto=True,
        fecha_apertura=datetime.now(timezone.utc),
        motivo_apertura=motivo.strip(),
    )
    nuevo = replace(manifest, holdout=nuevo_holdout)
    _persistir(nuevo)
    return nuevo


# ── Loaders ──────────────────────────────────────────────────────────────


def cargar_train(manifest: SplitManifest) -> pd.DataFrame:
    return pd.read_parquet(manifest.train.archivo)


def cargar_val(manifest: SplitManifest) -> pd.DataFrame:
    return pd.read_parquet(manifest.val.archivo)


def cargar_holdout(manifest: SplitManifest) -> pd.DataFrame:
    """Rechazo duro (HD5): sin apertura previa, esto explota. Nunca devuelve vacío."""
    if not manifest.holdout.abierto:
        raise HoldoutCerradoError(
            "El holdout está bajo llave. "
            "Use abrir_holdout() con confirmación explícita antes de cargarlo."
        )
    return pd.read_parquet(manifest.holdout.archivo)


# ── Estado ───────────────────────────────────────────────────────────────


def estado(manifest: SplitManifest) -> dict:
    return {
        "split_id": manifest.split_id,
        "abierto": manifest.holdout.abierto,
        "fecha_apertura": manifest.holdout.fecha_apertura,
        "motivo_apertura": manifest.holdout.motivo_apertura,
        "train": f"{manifest.train.inicio_utc} → {manifest.train.fin_utc} ({manifest.train.n_velas:,} velas)",
        "val": f"{manifest.val.inicio_utc} → {manifest.val.fin_utc} ({manifest.val.n_velas:,} velas)",
        "holdout": f"{manifest.holdout.inicio_utc} → {manifest.holdout.fin_utc} ({manifest.holdout.n_velas:,} velas)",
        "notas_regimen": manifest.notas_regimen,
    }
