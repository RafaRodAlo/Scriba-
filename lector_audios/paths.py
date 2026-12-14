"""Rutas que funcionan igual en desarrollo y dentro del .exe (PyInstaller)."""
import os
import sys
import tempfile
from pathlib import Path

from . import DATA_FOLDER


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


def resource(*parts: str) -> Path:
    """Recursos de solo lectura (iconos): junto al codigo o dentro del .exe."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base.joinpath(*parts)


# ---------- carpetas de modelos ----------
def bundled_models_dir() -> Path:
    """La carpeta «models» que va al lado del .exe (aqui viene incluido «small»)."""
    return app_dir() / "models"


def user_models_dir() -> Path:
    """Carpeta propia de cada usuario de Windows, por si la de al lado del .exe no se puede escribir."""
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    return base / DATA_FOLDER / "models"   # nombre antiguo a proposito


def _writable(d: Path) -> bool:
    try:
        d.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=d):
            pass
        return True
    except OSError:
        return False


def download_dir() -> Path:
    """Donde se guardaran los modelos que haya que descargar (la de al lado del .exe si se puede escribir)."""
    d = bundled_models_dir()
    if _writable(d):
        return d
    u = user_models_dir()
    u.mkdir(parents=True, exist_ok=True)
    return u


def _has_model(root: Path, name: str) -> bool:
    snaps = root / f"models--Systran--faster-whisper-{name}" / "snapshots"
    try:
        return any((s / "model.bin").exists() for s in snaps.iterdir())
    except OSError:
        return False


def model_root(name: str) -> Path:
    """Carpeta donde esta el modelo, o donde se descargara si aun no esta."""
    for root in (bundled_models_dir(), user_models_dir()):
        if _has_model(root, name):
            return root
    return download_dir()


def model_installed(name: str) -> bool:
    return any(_has_model(r, name) for r in (bundled_models_dir(), user_models_dir()))


# ---------- modelos de deteccion de hablantes ----------
SEG_NAME = "sherpa-onnx-pyannote-segmentation-3-0"
EMB_NAME = "3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx"


def diarization_models():
    """(segmentacion, embeddings) si estan en alguna carpeta «models/diarization»; si no, None."""
    for root in (bundled_models_dir(), user_models_dir()):
        seg = root / "diarization" / SEG_NAME / "model.onnx"
        emb = root / "diarization" / EMB_NAME
        if seg.exists() and emb.exists():
            return seg, emb
    return None
