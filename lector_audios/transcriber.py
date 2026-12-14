"""Transcripcion local y offline con faster-whisper, en un hilo aparte."""
from PySide6.QtCore import QThread, Signal

from .audio_io import SR, load_audio
from .i18n import explain
from .paths import download_dir, model_root


SENSITIVE_VAD = dict(threshold=0.3, min_speech_duration_ms=100, min_silence_duration_ms=300, speech_pad_ms=300)


class TranscribeWorker(QThread):
    segment = Signal(float, float, str)  # inicio, fin, texto
    progress = Signal(int)               # 0-100
    status = Signal(str)
    failed = Signal(str)

    def __init__(self, audio_path: str, model_size: str = "small", language: str = "es", task: str = "transcribe",
                 sensitive: bool = False, start_at: float = 0.0, prompt: str = ""):
        super().__init__()
        self.start_at = max(0.0, start_at)   # segundos (del reproductor) desde los que CONTINUAR una transcripcion a medias
        self.prompt = prompt                  # ultima frase ya transcrita: Whisper sigue con el mismo estilo
        self.audio_path = audio_path
        self.model_size = model_size
        self.language = language   # "es", "en"... o None para que lo detecte Whisper
        self.sensitive = sensitive  # detecta tambien voces bajas e interjecciones («si», «aja»)
        self.task = task           # "transcribe" o "translate" (traduce al INGLES, funcion oficial de Whisper)
        self._cancel = False

    def cancel(self):
        self._cancel = True

    @property
    def cancelled(self) -> bool:
        return self._cancel

    def run(self):
        try:
            from faster_whisper import WhisperModel

            self.status.emit("Cargando modelo...")
            common = dict(device="cpu", compute_type="int8", download_root=str(model_root(self.model_size)))
            try:
                # Primero solo en local: asi funciona sin conexion y arranca sin esperar a la red.
                model = WhisperModel(self.model_size, local_files_only=True, **common)
            except Exception:  # noqa: BLE001  (el modelo no esta en la carpeta «models»)
                self.status.emit(f"Descargando el modelo «{self.model_size}» (necesita internet, solo esta vez)...")
                try:
                    model = WhisperModel(self.model_size, **common)
                except Exception as exc:  # noqa: BLE001
                    self.failed.emit(
                        f"El modelo «{self.model_size}» no está en este equipo y no se pudo descargar "
                        f"(¿sin conexión?).\n\nElige el modelo «small», que viene incluido, "
                        f"o conéctate a internet una vez para descargar «{self.model_size}» (se guardará en {download_dir()}).\n\n"
                        f"Detalle técnico (mensaje original, en inglés): {exc}")
                    return
            self.status.emit("Transcribiendo...")
            audio, timeline = load_audio(self.audio_path)   # con el silencio inicial; los tiempos se ajustan al reproductor
            total = max(len(audio) / SR, 0.001)
            skip = timeline.unfix(self.start_at) if self.start_at > 0 else 0.0   # segundos ya transcritos
            clip = audio[int(skip * SR):]
            if len(clip) < SR // 2:                       # no queda nada que transcribir
                self.progress.emit(100)
                self.status.emit("Transcripcion terminada")
                return
            segments, _info = model.transcribe(
                clip,
                language=self.language or None,
                task=self.task,
                vad_filter=True,
                vad_parameters=SENSITIVE_VAD if self.sensitive else None,
                beam_size=3,
                initial_prompt=self.prompt or None,
            )
            for seg in segments:
                if self._cancel:
                    self.status.emit("Cancelado")
                    return
                text = seg.text.strip()
                start, end = seg.start + skip, seg.end + skip
                if text:
                    self.segment.emit(timeline.fix(start), timeline.fix(end), text)
                self.progress.emit(min(100, int(end / total * 100)))
            self.progress.emit(100)
            self.status.emit("Transcripcion terminada")
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(explain(exc))
