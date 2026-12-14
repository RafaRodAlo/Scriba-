"""Proceso aparte para detectar hablantes.

Por que un proceso y no un hilo: sherpa-onnx retiene el GIL de Python mientras analiza (medido: la ventana se quedaba
sin responder hasta ~15 s en audios de minutos). En otro proceso la ventana no se entera.

Lo lanza `diarizer.DiarizeWorker` con el mismo programa (`Scriba.exe --diarize-child ...`; en desarrollo,
`python main.py --diarize-child ...`). Se habla por ficheros en una carpeta temporal que crea el padre:
  progress.txt  porcentaje (0-100), se reescribe a medida que avanza
  result.json   {"turns": [[inicio, fin, hablante], ...]} con los tiempos ya corregidos a la linea del reproductor
  error.txt     el motivo en español, si falla
No usa stdout: en la app empaquetada (sin consola) no existe."""
import json
import os
import sys
from pathlib import Path

CHILD_FLAG = "--diarize-child"
EXIT_OK, EXIT_ERROR, EXIT_ORPHAN = 0, 1, 3

_ERROR_INVALID_PARAMETER = 87    # OpenProcess: ese proceso ya no existe
_SYNCHRONIZE = 0x00100000
_WAIT_TIMEOUT = 0x102


def parent_alive(pid: int) -> bool:
    """False solo si se sabe seguro que el proceso `pid` ya no existe (para no dejar el analisis huerfano)."""
    if pid <= 0:
        return True
    if sys.platform == "win32":
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = ctypes.c_void_p
        handle = kernel32.OpenProcess(_SYNCHRONIZE, False, pid)
        if not handle:
            return ctypes.get_last_error() != _ERROR_INVALID_PARAMETER
        try:
            return kernel32.WaitForSingleObject(ctypes.c_void_p(handle), 0) == _WAIT_TIMEOUT
        finally:
            kernel32.CloseHandle(ctypes.c_void_p(handle))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        pass
    return True


def run(audio: str, workdir: str, num_speakers: str = "0", threads: str = "0", parent_pid: str = "0") -> int:
    """Detecta los hablantes de `audio` y deja el resultado en `workdir`. Devuelve el codigo de salida del proceso."""
    work = Path(workdir)
    ppid = int(parent_pid)
    last = [-1]

    def progress(percent: int) -> None:
        if not parent_alive(ppid):
            os._exit(EXIT_ORPHAN)        # la app ya no esta: nadie va a leer el resultado
        if percent != last[0]:
            last[0] = percent
            try:
                (work / "progress.txt").write_text(str(percent), encoding="ascii")
            except OSError:
                pass

    try:
        if not parent_alive(ppid):
            return EXIT_ORPHAN
        from .audio_io import load_audio
        from .diarizer import diarize

        samples, timeline = load_audio(audio)           # misma linea de tiempo que el reproductor
        turns = diarize(samples, int(num_speakers), progress, int(threads))
        payload = {"turns": [[timeline.fix(s), timeline.fix(e), int(spk)] for s, e, spk in turns]}
        (work / "result.json").write_text(json.dumps(payload), encoding="utf-8")
        return EXIT_OK
    except Exception as exc:  # noqa: BLE001
        try:
            from .i18n import explain
            message = explain(exc)
        except Exception:  # noqa: BLE001
            message = f"Ha ocurrido un error inesperado al detectar hablantes: {exc!r}"
        try:
            (work / "error.txt").write_text(message, encoding="utf-8")
        except OSError:
            pass
        return EXIT_ERROR
