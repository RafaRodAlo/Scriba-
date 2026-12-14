"""Carga del audio respetando la linea de tiempo del reproductor.

Dos desajustes habituales en grabaciones de videollamada y videos (medidos en un video real de 55 min):
1. El audio empieza mas tarde que el contenedor (el video en 0 s y el audio en 31 s). El reproductor cuenta
   esos 31 s, pero al decodificar solo salen las muestras: todos los tiempos salian ~31 s antes.
   -> se anade ese silencio inicial.
2. Los sellos de tiempo del audio avanzan algo mas rapido (o lento) que las muestras: 3304 s de sellos
   frente a 3308 s de muestras (0,1 %). El reproductor sigue los sellos, asi que el texto se iba
   adelantando hasta ~3,5 s al final del video.
   -> se escalan los tiempos con la relacion entre ambos (`Timeline.fix`)."""
from dataclasses import dataclass

import av
import numpy as np
from faster_whisper.audio import decode_audio

SR = 16000
MIN_DRIFT_SECONDS = 0.5       # menos que esto en todo el archivo: no se corrige (es el redondeo normal del codificador)
MAX_SCALE_ERROR = 0.01        # una escala fuera de 1 +- 1 % no es deriva: es un dato raro, se ignora


@dataclass(frozen=True)
class Timeline:
    """Convierte tiempos de las muestras decodificadas (+ desfase inicial) a tiempos del reproductor."""
    offset: float = 0.0       # segundos de silencio inicial anadidos
    scale: float = 1.0        # sellos de tiempo / muestras (<1: el reproductor va mas rapido que las muestras)

    def fix(self, t: float) -> float:
        return self.offset + (t - self.offset) * self.scale if t > self.offset and self.scale != 1.0 else t

    def unfix(self, t: float) -> float:
        """Lo contrario de fix: de un tiempo del reproductor al de las muestras (para continuar desde ahi)."""
        return self.offset + (t - self.offset) / self.scale if t > self.offset and self.scale != 1.0 else t


def _open_audio(path):
    c = av.open(path)
    return c, c.streams.audio[0]


def leading_offset(path: str) -> float:
    """Segundos que el audio empieza despues del origen del archivo (0 si no hay desfase)."""
    try:
        c, a = _open_audio(path)
        with c:
            if a.start_time is None:
                return 0.0
            origin = (c.start_time or 0) / 1_000_000          # origen del contenedor (microsegundos)
            start = float(a.start_time * a.time_base)
            off = start - origin
            return off if off > 0.05 else 0.0                  # <50 ms = retardo normal del codificador
    except (av.error.FFmpegError, IndexError, ValueError, OSError):
        return 0.0


def timestamp_span(path: str) -> float:
    """Duracion del audio segun sus sellos de tiempo (primer paquete hasta el final del ultimo); 0 si no se sabe."""
    try:
        c, a = _open_audio(path)
        with c:
            first = last = None
            prev_t0 = None
            for pkt in c.demux(a):
                if pkt.pts is None or pkt.size == 0:
                    continue
                t0 = float(pkt.pts * pkt.time_base)
                step = float(pkt.duration * pkt.time_base) if pkt.duration else (t0 - prev_t0 if prev_t0 is not None else 0.0)
                if first is None:
                    first = t0
                last = t0 + step
                prev_t0 = t0
            return (last - first) if first is not None and last is not None else 0.0
    except (av.error.FFmpegError, IndexError, ValueError, OSError):
        return 0.0


def drift_scale(path: str, decoded_seconds: float) -> float:
    """Relacion sellos/muestras si hay deriva apreciable; 1.0 si no."""
    span = timestamp_span(path)
    if span <= 0 or decoded_seconds <= 0 or abs(span - decoded_seconds) < MIN_DRIFT_SECONDS:
        return 1.0
    scale = span / decoded_seconds
    return scale if abs(scale - 1.0) <= MAX_SCALE_ERROR else 1.0


def load_audio(path: str):
    """Devuelve (audio float32 16 kHz mono con el silencio inicial incluido, Timeline).
    Los tiempos que salgan de analizar ese audio se pasan por `Timeline.fix` para que coincidan con el reproductor."""
    sig = decode_audio(path, sampling_rate=SR)
    scale = drift_scale(path, len(sig) / SR)
    off = leading_offset(path)
    if off > 0:
        sig = np.concatenate([np.zeros(int(round(off * SR)), dtype=np.float32), sig])
    return sig, Timeline(off, scale)
