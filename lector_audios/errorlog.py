"""Registro de errores internos. El programa empaquetado no tiene consola, asi que un error inesperado
pasaba sin dejar rastro; ahora se anota en %APPDATA%\\LectorAudios\\errores.log para poder diagnosticarlo."""
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path

from . import settings


def log_path() -> Path:
    return settings.data_dir() / "errores.log"


def write(exc_type, exc, tb) -> str:
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    try:
        with open(log_path(), "a", encoding="utf-8") as f:
            f.write(f"=== {datetime.now():%Y-%m-%d %H:%M:%S} ===\n{text}\n")
    except OSError:
        pass
    return text


def install(notify=None) -> None:
    """Anota cualquier excepcion no controlada (tambien las de hilos). `notify(texto)` avisa en pantalla."""
    def hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            return
        write(exc_type, exc, tb)
        if notify is not None and threading.current_thread() is threading.main_thread():
            try:
                notify(f"Se produjo un error interno; está anotado en {log_path()}")
            except Exception:  # noqa: BLE001  (el aviso nunca debe causar otro error)
                pass
        sys.__excepthook__(exc_type, exc, tb)

    sys.excepthook = hook
    threading.excepthook = lambda args: hook(args.exc_type, args.exc_value, args.exc_traceback)
