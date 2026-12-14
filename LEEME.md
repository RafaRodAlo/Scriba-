# Scriba (para desarrollo)

Antes se llamaba «Lector de audios». El nombre visible está en un solo sitio: `APP_NAME` / `EXE_NAME` en
`lector_audios\__init__.py` (el paquete de código conserva el nombre `lector_audios`; el usuario no lo ve).
**Compatibilidad:** la carpeta de datos sigue siendo `%APPDATA%\LectorAudios` (`DATA_FOLDER`) y `textfile.py` acepta las copias con
cabecera `# Scriba` y las antiguas `# Sonora` y `# Lector de audios` (se siguen leyendo). No cambiar ninguna de las dos cosas sin migrar copiando.

App de escritorio (PySide6) que transcribe audio **en local y sin internet** con faster-whisper (CPU, int8),
permite revisar la transcripción mientras se reproduce, marcar o detectar hablantes (sherpa-onnx) y exportar a .txt u .odt.
Guía para usuarios: `GUIA_USUARIO.md`.

## Desarrollo
```
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python main.py
```
- `av<18` fijado: faster-whisper 1.2.1 usa `av.open(metadata_errors=...)`, que PyAV 19 eliminó. Revisar al actualizar.
- `sherpa-onnx` fijado en 2.0.3 (API de diarización comprobada con esa versión).

## Pruebas
```
.venv\Scripts\python -m unittest discover -s tests -v
```
110 pruebas (formato de copias y copias de antes del cambio de nombre, exportación .txt/.docx/.odt/.pdf/.srt/.vtt, textos en español, silencios, búsqueda, recuperación, desfase de audio, idioma y traducción, hablantes —también que corre en otro proceso sin congelar la ventana—, ventana).
Usan una carpeta APPDATA temporal y los audios ficticios de `tests\fixtures`. Las que necesitan los modelos se omiten si no están.

## Estructura (`lector_audios\`)
| Módulo | Qué hace |
|---|---|
| `ui.py` | Ventana principal: barra lateral, lista de frases, reproductor, búsqueda, silencios |
| `transcriber.py`, `audio_io.py` | Transcripción en hilo aparte; carga del audio respetando su línea de tiempo (desfase inicial) |
| `diarizer.py`, `diar_child.py` | Detección de hablantes (propuesta que el revisor corrige). **Va en un proceso aparte**: `DiarizeWorker` (con la misma interfaz que un hilo, más `cancel()`) lanza el mismo programa con `--diarize-child` (`Scriba.exe`, o `python main.py` en desarrollo) y `diar_child.py` hace el trabajo y deja `progress.txt`, `result.json` o `error.txt` en una carpeta temporal. Motivo: sherpa-onnx retiene el GIL y en un hilo la ventana se quedaba parada hasta ~20 s. El hijo se para solo si la app muere. No usa stdout (el .exe no tiene consola) |
| `exporter.py`, `export_ui.py` (formato y tiempos), `shell.py` (Abrir carpeta) | Exportación a Word (.docx), PDF, .odt y .txt con tres modos de tiempos: cada intervalo con su hora (por defecto), intervenciones unidas, o sin tiempos; sin hablante no se escribe nombre |
| `i18n.py` | Todo en español: carga la traducción de Qt (botones Sí/No/Aceptar/Cancelar, menús de copiar y pegar) con `i18n.install(app)` ANTES de crear ventanas, y `explain()` / `player_error()` explican en español los errores de las librerías (dejando el original como «detalle técnico»). Si se añade un `QMessageBox` o un `except` que enseñe `str(exc)`, usarlos |
| `player_ui.py`, `widgets.py` | Reproductor con subtítulos y edición en directo; barra de reproducción que salta al hacer clic |
| `subtitles.py` | Subtítulos .srt y .vtt (una línea de tiempo por frase, partiendo las largas) |
| `textfile.py`, `project.py`, `recovery.py`, `recovery_ui.py` | Copias en texto plano recuperables (junto al audio y en `%APPDATA%\LectorAudios\recuperacion`); lee también el formato `.json` antiguo |
| `errorlog.py` | Anota los errores internos en `%APPDATA%\LectorAudios\errores.log` (el .exe no tiene consola) |
| `search.py` | Búsqueda sin distinguir mayúsculas ni tildes |
| `models_ui.py`, `paths.py` | Ayuda de modelos y rutas (carpeta `models` junto al .exe, o la del usuario si no se puede escribir) |
| `theme.py`, `onboarding.py`, `settings.py` | Aspecto «Azul eléctrico» (como Garra), logo, bienvenida y preferencias |

## Logo (`assets\logo\`)
S hecha de barras de onda con estela (propuesta C2). `scriba.svg` (con baldosa), `scriba_lisa.svg` (24 px o menos: las barras
se emborronan), `scriba_marca.svg` (sin baldosa, barra lateral; `theme.logo()` cambia su color por el del tema) y `scriba.ico`
(7 tamaños, para el .exe y la ventana). Se regeneran con
`assets\logo\generador\build_final.py <carpeta_salida> <carpeta_del_generador>` (con `QT_QPA_FONTDIR=C:/Windows/Fonts` y
`QT_QPA_PLATFORM=offscreen`). Las propuestas descartadas están en `assets\logo_propuestas\`.

## Modelos (carpeta `models\`, junto al .exe)
- Whisper `small` (`models--Systran--faster-whisper-small`), incluido en el paquete. `medium` ya **no** se incluye: la app lo descarga sola si se elige (internet una vez, ~1,5 GB).
- `diarization\`: segmentación pyannote 3.0 (licencia MIT) y embeddings 3D-Speaker (repositorio Apache-2.0).
  Se descargaron de las releases de sherpa-onnx; no hay descarga automática. Comprobar licencias antes de repartir fuera.

## Empaquetar (el usuario final no necesita Python)
`.\build.ps1` genera `dist\Scriba\` con el .exe, `models\` y la guía (≈0,9 GB). Los archivos intermedios de
PyInstaller van a `%TEMP%\scriba_build`. Comprobaciones sin ventana del .exe:
`Scriba.exe --selftest audio.wav salida.txt`, `--selftest-diar audio.wav salida.txt` (por el mismo camino que la app, en otro proceso, y anota cuánto se paró la «ventana»), `--selftest-player video.mp4 salida.txt`, `--selftest-export carpeta salida.txt` (escribe .docx, .pdf, .odt y .txt de prueba en la carpeta) y `--selftest-i18n salida.txt` (comprueba Sí/No/Aceptar/Cancelar).
