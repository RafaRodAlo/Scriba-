"""Todo en español: la traduccion de Qt (botones «Sí/No/Aceptar/Cancelar», menus de copiar y pegar...) y la explicacion
en español de los errores que las librerias (Python, FFmpeg, Qt) escriben en ingles."""
import errno
import sys
from pathlib import Path

import PySide6
from PySide6.QtCore import QLibraryInfo, QTranslator

# Traducciones de Qt que usa la app: los botones y menus estandar (qtbase) y los mensajes del reproductor (qtmultimedia).
QT_TRANSLATIONS = ("qtbase", "qtmultimedia")
LANGUAGE = "es"


def _translation_dirs() -> list[Path]:
    dirs = []
    try:
        dirs.append(Path(QLibraryInfo.path(QLibraryInfo.TranslationsPath)))
    except Exception:  # noqa: BLE001
        pass
    dirs.append(Path(PySide6.__file__).resolve().parent / "translations")           # desarrollo
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        dirs.append(Path(meipass) / "PySide6" / "translations")                     # dentro del .exe
    return dirs


def install(app) -> list[str]:
    """Carga las traducciones de Qt al español. Hay que llamarlo ANTES de crear ventanas (los botones se rotulan al
    crearse). Devuelve las que se cargaron (vacio si no estan: la app sigue funcionando, con los botones en ingles)."""
    loaded = []
    for name in QT_TRANSLATIONS:
        for folder in _translation_dirs():
            tr = QTranslator(app)                          # con «app» de padre vive mientras viva la aplicacion
            if tr.load(f"{name}_{LANGUAGE}", str(folder)) and app.installTranslator(tr):
                loaded.append(name)
                break
    return loaded


class UserMessage(RuntimeError):
    """Un error cuyo texto YA esta escrito en español para el usuario: se enseña tal cual, sin envolverlo."""


MAX_DETAIL = 400


def explain(exc: BaseException) -> str:
    """Explicacion en español de un error. Si viene de una libreria, se añade su mensaje original (en ingles) como
    «detalle tecnico»: asi el usuario entiende que ha pasado y quien lo arregle tiene el dato exacto."""
    if isinstance(exc, UserMessage):
        return str(exc)
    names = {c.__name__ for c in type(exc).__mro__}
    code = getattr(exc, "errno", None)
    if "FFmpegError" in names:                        # av.error.*: es un OSError, asi que se mira antes que ellos
        head = ("No se pudo leer el audio: el archivo está dañado o su formato no es compatible. "
                "Prueba a convertirlo a mp3 o wav.")
    elif isinstance(exc, PermissionError):
        head = "No hay permiso para usar ese archivo o carpeta, o el archivo está abierto en otro programa (Word, un visor de PDF…)."
    elif isinstance(exc, FileNotFoundError):
        head = "No se encuentra el archivo o la carpeta: puede que se haya movido o borrado."
    elif isinstance(exc, OSError) and code == errno.ENOSPC:
        head = "No queda espacio libre en el disco."
    elif isinstance(exc, OSError) and code == errno.ENAMETOOLONG:
        head = "El nombre o la ruta del archivo es demasiado largo."
    elif isinstance(exc, MemoryError):
        head = "El equipo se ha quedado sin memoria. Cierra otros programas o prueba con un audio más corto."
    elif isinstance(exc, OSError):
        head = "No se pudo leer o escribir el archivo."
    else:
        head = "Ha ocurrido un error inesperado."
    detail = " ".join(str(exc).split())
    if not detail:
        return head
    if len(detail) > MAX_DETAIL:
        detail = detail[:MAX_DETAIL - 1] + "…"
    return f"{head}\n\nDetalle técnico (mensaje original de la librería, en inglés): {detail}"


def player_error(error) -> str:
    """Por que no se puede reproducir un archivo (QMediaPlayer.Error), en español."""
    from PySide6.QtMultimedia import QMediaPlayer

    E = QMediaPlayer.Error
    texts = {
        E.FormatError: "Windows no admite el formato de este archivo; prueba a convertirlo a mp3, wav o mp4.",
        E.ResourceError: "no se puede abrir el archivo: puede que se haya movido, esté dañado o falte el códec.",
        E.AccessDeniedError: "no hay permiso para abrir el archivo.",
        E.NetworkError: "error de red al abrir el archivo.",
    }
    return texts.get(error, "el reproductor de Windows no puede abrir este archivo.")
