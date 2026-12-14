"""Deteccion automatica de hablantes, en local (sherpa-onnx): quien habla en cada momento.
Es una PROPUESTA que el revisor corrige: con voces solapadas o parecidas puede equivocarse."""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from .diar_child import CHILD_FLAG
from .i18n import UserMessage, explain
from .paths import diarization_models

MAX_SPEAKERS = 9
# Umbral para decidir si dos voces son la misma. Medido: con 0,5 una entrevista de 3 personas salio con 10 voces;
# con 0,8 salen 3 (igual que forzando 3), y un dialogo de 2 voces y una clase de 1 persona no cambian.
CLUSTER_THRESHOLD = 0.8


def diarize(samples, num_speakers: int = 0, progress=None, threads: int = 0):
    """Devuelve [(inicio, fin, hablante)] ordenado por tiempo. num_speakers=0: lo decide el programa.
    threads=0: la mitad de los hilos del equipo (lo mas rapido midiendo en solitario)."""
    import sherpa_onnx as so

    models = diarization_models()
    if not models:
        raise UserMessage("Faltan los modelos de detección de hablantes (carpeta models/diarization).")
    seg_model, emb_model = models
    threads = threads or max(1, (os.cpu_count() or 2) // 2)
    cfg = so.OfflineSpeakerDiarizationConfig(
        segmentation=so.OfflineSpeakerSegmentationModelConfig(
            pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(seg_model)),
            num_threads=threads),
        embedding=so.SpeakerEmbeddingExtractorConfig(model=str(emb_model), num_threads=threads),
        clustering=so.FastClusteringConfig(num_clusters=num_speakers if num_speakers > 0 else -1, threshold=CLUSTER_THRESHOLD),
        min_duration_on=0.3, min_duration_off=0.5)
    if not cfg.validate():
        raise UserMessage("La configuración de los modelos de hablantes no es válida.")
    sd = so.OfflineSpeakerDiarization(cfg)

    def cb(done, total):
        if progress:
            progress(int(done * 100 / max(total, 1)))
        return 0

    result = sd.process(samples, callback=cb).sort_by_start_time()
    return [(r.start, r.end, r.speaker) for r in result]


def analyze(segments: list[dict], turns: list[tuple], max_speakers: int = MAX_SPEAKERS, min_also: float = 0.4):
    """Para cada frase: (hablante principal 0..8 o None, [otros hablantes que tambien hablan durante ella]).
    El principal es el que mas tiempo habla; «tambien» = otros con al menos `min_also` segundos dentro de la frase
    (se pisan o hay un cambio de turno dentro de la misma frase). Se numeran por orden de aparicion."""
    order: dict[int, int] = {}
    for _s, _e, spk in sorted(turns):
        order.setdefault(spk, len(order))
    cap = lambda k: min(order[k], max_speakers - 1)  # noqa: E731
    mains, alsos = [], []
    for seg in segments:
        acc: dict[int, float] = {}
        if not seg.get("silence"):
            for s, e, spk in turns:
                ov = min(e, seg["end"]) - max(s, seg["start"])
                if ov > 0:
                    acc[spk] = acc.get(spk, 0.0) + ov
        if not acc:
            mains.append(None)
            alsos.append([])
            continue
        best = max(acc, key=acc.get)
        main = cap(best)
        mains.append(main)
        alsos.append(sorted({cap(k) for k, v in acc.items() if k != best and v >= min_also} - {main}))
    return mains, alsos, len(order)


def assign_speakers(segments: list[dict], turns: list[tuple], max_speakers: int = MAX_SPEAKERS):
    """Hablante principal (0..8 o None) de cada frase y numero de personas detectadas."""
    mains, _alsos, n = analyze(segments, turns, max_speakers)
    return mains, n


def child_command() -> tuple[str, list[str]]:
    """Programa y argumentos para lanzar el proceso de deteccion: el propio .exe, o `python main.py` en desarrollo."""
    if getattr(sys, "frozen", False):
        return sys.executable, [CHILD_FLAG]
    return sys.executable, [str(Path(__file__).resolve().parent.parent / "main.py"), CHILD_FLAG]


class DiarizeWorker(QObject):
    """Detecta hablantes en un PROCESO aparte (ver diar_child.py): la ventana no se congela mientras tanto.
    Misma interfaz que tenia como QThread (start, isRunning, wait y las senales), mas `cancel()`."""
    progress = Signal(int)
    finished_ok = Signal(list)     # [(inicio, fin, hablante)]
    failed = Signal(str)
    finished = Signal()            # al acabar, bien o mal (tambien si se cancela)

    POLL_MS = 250                  # cada cuanto se lee el avance que escribe el proceso

    def __init__(self, audio_path: str, num_speakers: int = 0, threads: int = 0):
        super().__init__()
        self.audio_path = audio_path
        self.num_speakers = num_speakers
        self.threads = threads
        self._proc: QProcess | None = None
        self._workdir: Path | None = None
        self._running = False
        self._cancelled = False
        self._last_percent = -1
        self._timer = QTimer(self)
        self._timer.setInterval(self.POLL_MS)
        self._timer.timeout.connect(self._poll)

    def isRunning(self) -> bool:
        return self._running

    def start(self) -> None:
        if self._running:
            return
        self._cancelled = False
        self._last_percent = -1
        self._running = True
        try:
            self._workdir = Path(tempfile.mkdtemp(prefix="scriba_diar_"))
        except OSError as exc:
            self._finish(error=explain(exc))
            return
        program, args = child_command()
        args += [self.audio_path, str(self._workdir), str(self.num_speakers), str(self.threads), str(os.getpid())]
        self._proc = QProcess(self)
        self._proc.finished.connect(self._on_process_finished)
        self._proc.errorOccurred.connect(self._on_process_error)
        self._proc.start(program, args)
        self._timer.start()

    def cancel(self) -> None:
        """Interrumpe la deteccion: se mata el proceso y no se emite ni resultado ni error, solo `finished`."""
        if self._running and self._proc is not None:
            self._cancelled = True
            self._proc.kill()

    def wait(self, msecs: int = 60000) -> bool:
        if not self._running or self._proc is None:
            return True
        done = self._proc.waitForFinished(msecs)
        if done and self._running:          # por si la senal aun no ha llegado
            self._on_process_finished(self._proc.exitCode(), self._proc.exitStatus())
        return done

    # ---- interno ----
    def _poll(self) -> None:
        if self._workdir is None:
            return
        try:
            percent = int((self._workdir / "progress.txt").read_text(encoding="ascii").strip())
        except (OSError, ValueError):
            return
        if percent > self._last_percent:
            self._last_percent = percent
            self.progress.emit(percent)

    def _on_process_error(self, error) -> None:
        if error == QProcess.ProcessError.FailedToStart:        # en este caso no llega `finished`
            self._finish(error="No se pudo iniciar el proceso que detecta los hablantes. "
                               "Si tienes un antivirus, comprueba que no lo ha bloqueado.")

    def _on_process_finished(self, code: int, status) -> None:
        crashed = status == QProcess.ExitStatus.CrashExit
        self._finish(code=code, crashed=crashed)

    def _finish(self, code: int = 0, crashed: bool = False, error: str = "") -> None:
        if not self._running:
            return
        self._running = False
        self._timer.stop()
        turns = None
        if not error and not self._cancelled:
            self._poll()
            turns, error = self._read_outcome(code, crashed)
        self._cleanup()
        if not self._cancelled:
            if turns is not None:
                self.finished_ok.emit(turns)
            else:
                self.failed.emit(error)
        self.finished.emit()

    def _read_outcome(self, code: int, crashed: bool):
        """(turnos, "") si salio bien; (None, motivo en español) si no."""
        if self._workdir is not None:
            if code == 0 and not crashed:
                try:
                    data = json.loads((self._workdir / "result.json").read_text(encoding="utf-8"))
                    return [(float(s), float(e), int(k)) for s, e, k in data["turns"]], ""
                except (OSError, ValueError, KeyError, TypeError):
                    pass
            try:
                text = (self._workdir / "error.txt").read_text(encoding="utf-8").strip()
                if text:
                    return None, text
            except OSError:
                pass
        return None, (f"El proceso que detecta los hablantes se cerró de forma inesperada (código {code}). "
                      "Prueba con un audio más corto o cierra otros programas para liberar memoria.")

    def _cleanup(self) -> None:
        """Quita la carpeta temporal de esta deteccion (la creo yo en start(); no es nada del usuario)."""
        if self._workdir is not None:
            shutil.rmtree(self._workdir, ignore_errors=True)
            self._workdir = None
        if self._proc is not None:
            self._proc.deleteLater()
            self._proc = None
