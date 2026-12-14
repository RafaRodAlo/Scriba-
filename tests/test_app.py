"""Pruebas de regresion de Scriba (antes «Sonora» y «Lector de audios»).

Ejecutar desde la carpeta del proyecto:
    .venv\\Scripts\\python.exe -m unittest discover -s tests -v

Usan una carpeta APPDATA temporal (no tocan tus copias reales) y audios de prueba ficticios.
Las pruebas que necesitan los modelos de voz se omiten si no estan en la carpeta «models».
"""
import atexit
import os
import shutil
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
_TMP = tempfile.mkdtemp(prefix="lector_tests_")
atexit.register(shutil.rmtree, _TMP, ignore_errors=True)   # cada ejecucion limpia SU carpeta temporal
os.environ["APPDATA"] = _TMP                         # copias y preferencias de prueba
os.environ["LOCALAPPDATA"] = str(Path(_TMP) / "local")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# sin ventana, Qt no encuentra las fuentes de Windows: sin ellas el PDF saldria sin texto
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QEventLoop, Qt, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QWidget  # noqa: E402

from lector_audios import (audio_io, export_ui, exporter, i18n, paths, project, recovery, search,  # noqa: E402
                           textfile, theme)
from lector_audios.diarizer import assign_speakers, diarize  # noqa: E402

APP = QApplication.instance() or QApplication([])
APP.setStyle("Fusion")
theme.apply(APP, "light")
I18N_LOADED = i18n.install(APP)      # botones y menus de Qt en español, como en main.py

SPEAKERS = ["Ana", "Luis"] + [f"Hablante {i}" for i in range(3, 10)]
SEGS = [
    {"start": 1.0, "end": 9.0, "text": "Buenos días a todos.", "speaker": 0},
    {"start": 9.0, "end": 15.0, "text": "Hoy revisamos el presupuesto.", "speaker": 0},
    {"start": 15.5, "end": 20.2, "text": "De acuerdo: ¿y los plazos?", "speaker": 1},
    {"start": 21.0, "end": 24.0, "text": "Hablo yo otra vez.", "speaker": 0},
    {"start": 24.0, "end": 26.0, "text": "Sin marcar aún.", "speaker": None},
]


SHORT = [  # frases de menos de 7 s: cada una es un subtitulo
    {"start": 1.0, "end": 5.0, "text": "Buenos días a todos.", "speaker": 0},
    {"start": 5.0, "end": 9.0, "text": "Hoy revisamos el presupuesto.", "speaker": 0},
    {"start": 9.5, "end": 14.0, "text": "De acuerdo.", "speaker": 1},
]


def copy_of(segs=SEGS):
    return [dict(s) for s in segs]


def pick_export(fmt, times="phrase"):
    """Simula el dialogo «Exportar»: formato y tiempos elegidos."""
    export_ui.choose_options = lambda *a, **k: {"format": fmt, "times": times}


class TextFileTests(unittest.TestCase):
    def test_roundtrip(self):
        text = textfile.dumps("C:/x/audio ñ.mp3", "2026-12-05T18:00:00", False, True, SPEAKERS, SEGS)
        back = textfile.loads(text)
        self.assertEqual([(s["start"], s["end"], s["text"], s["speaker"]) for s in back["segments"]],
                         [(s["start"], s["end"], s["text"], s["speaker"]) for s in SEGS])
        self.assertEqual(back["speakers"], SPEAKERS)
        self.assertEqual(back["audio"], "C:/x/audio ñ.mp3")
        self.assertFalse(back["exported"])
        self.assertTrue(back["offered"])

    def test_names_with_colon_and_hash(self):
        sp = ["Dr: Pérez (#1)"] + SPEAKERS[1:]
        seg = [{"start": 0, "end": 1, "text": "hola: qué tal", "speaker": 0}]
        back = textfile.loads(textfile.dumps("a.mp3", "2026-12-05T18:00:00", True, False, sp, seg))
        self.assertEqual(back["segments"][0]["text"], "hola: qué tal")
        self.assertEqual(back["speakers"][0], "Dr: Pérez (#1)")

    def test_rejects_other_files(self):
        with self.assertRaises(ValueError):
            textfile.loads("esto no es una copia")

    def test_silence_rows_not_saved(self):
        segs = copy_of() + [{"start": 30, "end": 50, "text": "(silencio)", "speaker": None, "silence": True}]
        text = textfile.dumps("a.mp3", "2026-12-05T18:00:00", False, False, SPEAKERS, segs)
        self.assertEqual(sum(1 for ln in text.splitlines() if ln.startswith("[")), len(SEGS))

    def test_unassigned_line_has_no_name(self):
        seg = [{"start": 4.18, "end": 9.74, "text": "Bueno, como podéis ver, empezamos hoy", "speaker": None}]
        text = textfile.dumps("a.mp3", "2026-12-11T10:00:00", False, False, SPEAKERS, seg)
        self.assertIn("[00:00:04.18 - 00:00:09.74] (#-): Bueno, como podéis ver, empezamos hoy", text)
        self.assertNotIn("Sin asignar", text)
        back = textfile.loads(text)["segments"][0]
        self.assertEqual((back["text"], back["speaker"]), ("Bueno, como podéis ver, empezamos hoy", None))

    def test_old_unassigned_format_still_loads(self):
        old = textfile.dumps("a.mp3", "x", False, False, SPEAKERS, SEGS).replace("(#-): ", "(#-) Sin asignar: ")
        self.assertIn("(#-) Sin asignar: Sin marcar aún.", old)
        back = textfile.loads(old)["segments"]
        self.assertEqual([(x["text"], x["speaker"]) for x in back], [(x["text"], x["speaker"]) for x in SEGS])

    def test_complete_mark_roundtrip(self):
        for flag in (True, False, None):
            back = textfile.loads(textfile.dumps("a.mp3", "x", False, False, SPEAKERS, SEGS, flag))
            self.assertIs(back["complete"], flag)


class ExporterTests(unittest.TestCase):
    def test_merges_consecutive_same_speaker(self):
        blocks = exporter.build_blocks(SEGS, SPEAKERS)
        self.assertEqual([(b["name"], b["start"], b["end"]) for b in blocks][:2], [("Ana", 1.0, 15.0), ("Luis", 15.5, 20.2)])
        text = exporter.build_text(SEGS, SPEAKERS, times="block")
        self.assertIn("[00:00:01 - 00:00:15] Ana: Buenos días a todos. Hoy revisamos el presupuesto.", text)
        self.assertIn("[00:00:16 - 00:00:20] Luis:", text)

    def test_silence_does_not_break_merge_or_export(self):
        segs = [{"start": 0, "end": 5, "text": "uno", "speaker": 0},
                {"start": 5, "end": 25, "text": "(silencio)", "speaker": None, "silence": True},
                {"start": 25, "end": 30, "text": "dos", "speaker": 0}]
        blocks = exporter.build_blocks(segs, SPEAKERS)
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["text"], "uno dos")
        self.assertNotIn("silencio", exporter.build_text(segs, SPEAKERS))

    def test_odt_is_valid(self):
        out = Path(_TMP) / "x.odt"
        exporter.export_odt(str(out), SEGS, SPEAKERS, "Reunión de prueba")
        with zipfile.ZipFile(out) as z:
            first = z.infolist()[0]
            self.assertEqual(first.filename, "mimetype")
            self.assertEqual(first.compress_type, zipfile.ZIP_STORED)
            self.assertEqual(z.read("mimetype"), b"application/vnd.oasis.opendocument.text")
            content = z.read("content.xml").decode("utf-8")
        self.assertIn("Reunión de prueba", content)
        self.assertIn("[00:00:01 - 00:00:09]", content)                 # por defecto: cada intervalo con su hora
        self.assertIn("[00:00:09 - 00:00:15]", content)

    def test_export_file_by_extension(self):
        txt, odt = Path(_TMP) / "a.txt", Path(_TMP) / "a.odt"
        exporter.export_file(str(txt), SEGS, SPEAKERS)
        exporter.export_file(str(odt), SEGS, SPEAKERS)
        self.assertIn("Ana:", txt.read_text(encoding="utf-8"))
        self.assertTrue(zipfile.is_zipfile(odt))

    def test_every_interval_keeps_its_own_time_by_default(self):
        text = exporter.build_text(SEGS, SPEAKERS)
        self.assertEqual(text.splitlines(), [
            "[00:00:01 - 00:00:09] Ana: Buenos días a todos.",
            "[00:00:09 - 00:00:15] Ana: Hoy revisamos el presupuesto.",
            "[00:00:16 - 00:00:20] Luis: De acuerdo: ¿y los plazos?",
            "[00:00:21 - 00:00:24] Ana: Hablo yo otra vez.",
            "[00:00:24 - 00:00:26] Sin marcar aún."])
        merged = exporter.build_text(SEGS, SPEAKERS, times="block")        # la otra opcion: unidas por persona
        self.assertIn("[00:00:01 - 00:00:15] Ana: Buenos días a todos. Hoy revisamos el presupuesto.", merged)
        self.assertEqual(exporter.normalize_times(True), "phrase")
        self.assertEqual(exporter.normalize_times(False), "none")

    def test_no_name_when_unassigned_and_times_optional(self):
        text = exporter.build_text(SEGS, SPEAKERS)
        self.assertIn("[00:00:24 - 00:00:26] Sin marcar aún.", text)
        self.assertNotIn("Sin asignar", text)
        plain = exporter.build_text(SEGS, SPEAKERS, times=False)
        self.assertNotIn("[", plain)
        self.assertIn("Ana: Buenos días a todos. Hoy revisamos el presupuesto.", plain)
        self.assertTrue(plain.rstrip().endswith("\n\nSin marcar aún."))

    def _xml_parts(self, path):
        from xml.dom import minidom
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                if name.endswith((".xml", ".rels")):
                    minidom.parseString(z.read(name))          # XML bien formado (si no, Word/LibreOffice no lo abren)
            return {n: z.read(n).decode("utf-8") for n in z.namelist()}

    def test_docx_is_valid_with_and_without_times(self):
        out = Path(_TMP) / "x.docx"
        exporter.export_docx(str(out), SEGS, SPEAKERS, "Reunión <prueba> & más")
        parts = self._xml_parts(out)
        self.assertTrue({"[Content_Types].xml", "_rels/.rels", "word/document.xml", "word/styles.xml"} <= set(parts))
        doc = parts["word/document.xml"]
        self.assertIn("Reunión &lt;prueba&gt; &amp; más", doc)
        self.assertIn("[00:00:01 - 00:00:09] ", doc)
        self.assertIn("[00:00:09 - 00:00:15] ", doc)                     # un parrafo por intervalo, cada uno con su hora
        self.assertNotIn("[00:00:01 - 00:00:15]", doc)
        self.assertIn(">Ana: <", doc)
        self.assertNotIn("Sin asignar", doc)
        exporter.export_docx(str(out), SEGS, SPEAKERS, "x", times="block")
        merged = self._xml_parts(out)["word/document.xml"]
        self.assertIn("[00:00:01 - 00:00:15] ", merged)
        self.assertNotIn("[00:00:09 - 00:00:15]", merged)
        exporter.export_docx(str(out), SEGS, SPEAKERS, "x", times=False)
        self.assertNotIn("00:00:01", self._xml_parts(out)["word/document.xml"])

    def test_control_characters_do_not_break_documents(self):
        segs = [{"start": 0, "end": 1, "text": "hola\x0bqué\x01tal", "speaker": 0}]
        for ext, part in ((".docx", "word/document.xml"), (".odt", "content.xml")):
            out = Path(_TMP) / f"raro{ext}"
            exporter.export_file(str(out), segs, SPEAKERS, "t")
            self.assertIn("hola quétal", self._xml_parts(out)[part])      # \x0b cuenta como espacio; \x01 se quita

    def test_pdf_contains_the_text(self):
        from PySide6.QtPdf import QPdfDocument
        out = Path(_TMP) / "x.pdf"
        for times in (True, False):
            exporter.export_pdf(str(out), SEGS, SPEAKERS, "Reunión", times=times)
            self.assertTrue(out.read_bytes().startswith(b"%PDF"))
            doc = QPdfDocument()
            doc.load(str(out))
            text = " ".join(doc.getAllText(i).text() for i in range(doc.pageCount()))
            doc.close()
            self.assertIn("Buenos días", text)
            self.assertIn("Ana:", text)
            self.assertEqual("00:00:01" in text, times)

    def test_export_dialog_preview_and_subtitles(self):
        dlg = export_ui.ExportDialog(None, SEGS, SPEAKERS, ".srt", "phrase")
        self.assertFalse(dlg.timing.isEnabled())                      # los subtitulos siempre llevan tiempos
        dlg.fmt.setCurrentIndex(dlg.fmt.findData(".docx"))
        self.assertTrue(dlg.timing.isEnabled())
        self.assertEqual(dlg.timing.currentData(), "phrase")          # por defecto, cada intervalo con su hora
        pv = dlg.preview.text()
        self.assertIn("[00:00:01 - 00:00:09] Ana: Buenos días a todos.", pv)
        self.assertIn("[00:00:09 - 00:00:15] Ana: Hoy revisamos el presupuesto.", pv)
        dlg.timing.setCurrentIndex(dlg.timing.findData("block"))
        self.assertIn("[00:00:01 - 00:00:15] Ana: Buenos días", dlg.preview.text())
        dlg.timing.setCurrentIndex(dlg.timing.findData("none"))
        self.assertIn("Así queda:\nAna: Buenos días", dlg.preview.text())
        self.assertNotIn("[", dlg.preview.text())
        self.assertEqual(dlg.choice(), {"format": ".docx", "times": "none"})

    def test_saved_timing_understands_the_old_preference(self):
        self.assertEqual(export_ui.saved_timing({}), "phrase")
        self.assertEqual(export_ui.saved_timing({"export_times": True}), "phrase")
        self.assertEqual(export_ui.saved_timing({"export_times": False}), "none")
        self.assertEqual(export_ui.saved_timing({"export_timing": "block", "export_times": False}), "block")


class SpanishTests(unittest.TestCase):
    """Nada en ingles: botones y menus de Qt traducidos y errores de las librerias explicados en español."""

    def test_qt_translations_are_loaded(self):
        self.assertEqual(I18N_LOADED, ["qtbase", "qtmultimedia"])

    def test_standard_buttons_are_in_spanish(self):
        def labels(buttons):
            box = QMessageBox(QMessageBox.Question, "t", "x", buttons)
            return [b.text().replace("&", "") for b in box.buttons()]
        self.assertEqual(labels(QMessageBox.Yes | QMessageBox.No), ["Sí", "No"])
        self.assertEqual(labels(QMessageBox.Ok | QMessageBox.Cancel), ["Aceptar", "Cancelar"])

    def test_text_edit_context_menu_is_in_spanish(self):
        from PySide6.QtWidgets import QLineEdit
        edit = QLineEdit("hola")                                  # si se descarta, su menu se destruye con el
        menu = edit.createStandardContextMenu()
        names = " ".join(a.text().replace("&", "") for a in menu.actions())
        for english in ("Undo", "Cut", "Copy", "Paste", "Select All", "Delete"):
            self.assertNotIn(english, names)
        self.assertIn("Copiar", names)

    def test_errors_are_explained_in_spanish_keeping_the_original_as_detail(self):
        import errno
        msg = i18n.explain(PermissionError(errno.EACCES, "Permission denied", "C:/x/acta.docx"))
        self.assertTrue(msg.startswith("No hay permiso"))
        self.assertIn("Detalle técnico", msg)
        self.assertIn("Permission denied", msg)                  # el dato exacto, para quien lo arregle
        self.assertTrue(i18n.explain(FileNotFoundError(2, "No such file")).startswith("No se encuentra"))
        self.assertTrue(i18n.explain(OSError(errno.ENOSPC, "No space left")).startswith("No queda espacio"))
        self.assertTrue(i18n.explain(MemoryError()).startswith("El equipo se ha quedado sin memoria"))
        self.assertEqual(i18n.explain(ValueError("boom")).splitlines()[0], "Ha ocurrido un error inesperado.")
        self.assertEqual(i18n.explain(i18n.UserMessage("Faltan los modelos.")), "Faltan los modelos.")   # ya en español

    def test_unreadable_audio_gets_a_spanish_explanation(self):
        import av
        bad = Path(_TMP) / "roto.mp3"
        bad.write_bytes(b"esto no es un audio" * 50)
        try:
            av.open(str(bad)).close()
        except Exception as exc:  # noqa: BLE001  (el tipo exacto lo decide FFmpeg)
            text = i18n.explain(exc)
        else:
            self.skipTest("FFmpeg abrio el archivo roto")
        self.assertTrue(text.startswith("No se pudo leer el audio"), text)
        self.assertIn("convertirlo a mp3 o wav", text)

    def test_player_errors_are_spanish(self):
        from PySide6.QtMultimedia import QMediaPlayer
        for err in (QMediaPlayer.FormatError, QMediaPlayer.ResourceError, QMediaPlayer.AccessDeniedError,
                    QMediaPlayer.NetworkError, QMediaPlayer.NoError):
            text = i18n.player_error(err)
            self.assertTrue(text and not any(w in text for w in ("The ", "Cannot", "Could not", "error:")), text)


class ShellTests(unittest.TestCase):
    def test_explorer_gets_the_path_quoted_on_its_own(self):
        from lector_audios import shell
        # con la ruta entera entre comillas junto a «/select,» Explorer abria Documentos en vez de la carpeta
        self.assertEqual(shell.explorer_select_command(r"C:\Mis audios\reunión 1.wav"),
                         r'explorer /select,"C:\Mis audios\reunión 1.wav"')


class SubtitleTests(unittest.TestCase):
    def test_srt_keeps_each_phrase_and_names_speakers_on_change(self):
        from lector_audios import subtitles
        srt = subtitles.build_srt(SHORT, SPEAKERS)
        blocks = srt.strip().split("\n\n")
        self.assertEqual(len(blocks), len(SHORT))         # no se unen frases del mismo hablante
        self.assertTrue(blocks[0].startswith("1\n00:00:01,000 --> 00:00:05,000\nAna: Buenos días a todos."))
        self.assertNotIn("Ana:", blocks[1])               # mismo hablante que el anterior: sin repetir el nombre
        self.assertIn("Luis: De acuerdo", blocks[2])

    def test_vtt_header_and_dot_decimals(self):
        from lector_audios import subtitles
        vtt = subtitles.build_vtt(SHORT, SPEAKERS)
        self.assertTrue(vtt.startswith("WEBVTT\n\n00:00:01.000 --> 00:00:05.000"))

    def test_phrase_longer_than_seven_seconds_is_split_in_two(self):
        from lector_audios import subtitles
        cues = subtitles.build_cues(SEGS[:1], SPEAKERS)    # 8 s
        self.assertEqual(len(cues), 2)
        self.assertAlmostEqual(cues[0][1], cues[1][0])     # sin huecos entre los dos trozos

    def test_long_phrase_is_split_into_readable_cues(self):
        from lector_audios import subtitles
        long_text = " ".join(["palabra"] * 40)               # 319 caracteres en 20 s
        cues = subtitles.build_cues([{"start": 0.0, "end": 20.0, "text": long_text, "speaker": None}], SPEAKERS)
        self.assertGreaterEqual(len(cues), 3)
        for a, b, text in cues:
            self.assertLessEqual(b - a, 7.5)
            self.assertLessEqual(len(text.replace("\n", " ")), subtitles.MAX_CHARS + 12)
            self.assertTrue(all(len(line) <= subtitles.LINE_CHARS for line in text.split("\n")))
        self.assertAlmostEqual(cues[0][0], 0.0)
        self.assertAlmostEqual(cues[-1][1], 20.0)
        self.assertEqual(" ".join(c[2].replace("\n", " ") for c in cues), long_text)

    def test_silence_rows_never_become_subtitles(self):
        from lector_audios import subtitles
        segs = copy_of() + [{"start": 30, "end": 50, "text": "(silencio)", "speaker": None, "silence": True}]
        self.assertNotIn("silencio", subtitles.build_srt(segs, SPEAKERS))

    def test_export_file_writes_srt_and_vtt(self):
        srt, vtt = Path(_TMP) / "s.srt", Path(_TMP) / "s.vtt"
        exporter.export_file(str(srt), SEGS, SPEAKERS)
        exporter.export_file(str(vtt), SEGS, SPEAKERS)
        self.assertTrue(srt.read_text(encoding="utf-8").startswith("1\n00:00:01,000"))
        self.assertTrue(vtt.read_text(encoding="utf-8").startswith("WEBVTT"))


def pump(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def load_media(win, path, segments=None, speakers=None, **kw):
    """Abre el archivo en el reproductor y espera a que este cargado (o se rinde a los 8 s)."""
    from PySide6.QtMultimedia import QMediaPlayer
    win.open_media(path, segments, speakers, **kw)
    for _ in range(80):
        if win.player.mediaStatus() in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia):
            return True
        pump(100)
    return False


def QMediaPlayer_PAUSED():
    from PySide6.QtMultimedia import QMediaPlayer
    return QMediaPlayer.PausedState


PLAYER_SEGS = [{"start": 0.5, "end": 2.5, "text": "Buenos días a todos.", "speaker": 0},
               {"start": 3.0, "end": 5.0, "text": "Hoy revisamos el presupuesto.", "speaker": 1}]


class PlayerTests(unittest.TestCase):
    def setUp(self):
        from lector_audios.player_ui import PlayerWindow
        self.win = PlayerWindow()
        self.win.show()
        self.video = str(FIX / "video_prueba.mp4")

    def tearDown(self):
        self.win.close()

    def test_track_picks_the_cue_for_each_instant(self):
        from lector_audios.subtitles import Track
        t = Track([(1.0, 3.0, "uno"), (3.0, 5.0, "dos"), (8.0, 9.0, "tres")])
        self.assertEqual([t.at(x) for x in (0.5, 1.0, 2.9, 3.0, 5.0, 6.0, 8.5, 9.0)],
                         ["", "uno", "uno", "dos", "", "", "tres", ""])

    def test_subtitles_follow_the_position(self):
        if not load_media(self.win, self.video, PLAYER_SEGS, SPEAKERS):
            self.skipTest("este entorno no carga vídeo")
        self.assertTrue(self.win.view.has_video)
        seen = {}
        for ms in (200, 1000, 2700, 4000, 5500):
            self.win.player.setPosition(ms)
            pump(450)
            seen[ms] = self.win.view.shown_text().replace("\n", " ")
        self.assertEqual(seen[200], "")
        self.assertEqual(seen[1000], "Ana: Buenos días a todos.")
        self.assertEqual(seen[2700], "")
        self.assertEqual(seen[4000], "Luis: Hoy revisamos el presupuesto.")
        self.assertEqual(seen[5500], "")

    def test_subtitles_change_by_themselves_while_playing(self):
        if not load_media(self.win, self.video, PLAYER_SEGS, SPEAKERS):
            self.skipTest("este entorno no carga vídeo")
        self.win.player.setPosition(0)
        self.win.player.play()
        seen = []
        for _ in range(26):
            pump(250)
            t = self.win.view.shown_text().replace("\n", " ")
            if t and t not in seen:
                seen.append(t)
        self.win.player.pause()
        self.assertEqual(seen, ["Ana: Buenos días a todos.", "Luis: Hoy revisamos el presupuesto."])

    def test_video_frames_are_really_decoded(self):
        if not load_media(self.win, self.video, PLAYER_SEGS, SPEAKERS):
            self.skipTest("este entorno no carga vídeo")
        frames = []
        self.win.view.video.videoSink().videoFrameChanged.connect(lambda f: frames.append(f))
        self.win.player.play()
        pump(1500)
        self.win.player.pause()
        self.assertTrue(frames, "no llegó ningún fotograma")
        img = frames[-1].toImage()
        self.assertGreater(img.width(), 0)
        self.assertGreater(img.pixelColor(img.width() // 2, img.height() // 2).green(), 30)   # no es negro

    def test_audio_only_has_no_video_and_still_shows_text(self):
        if not load_media(self.win, str(FIX / "prueba.wav"), [{"start": 0, "end": 6, "text": "Hola.", "speaker": None}], SPEAKERS):
            self.skipTest("este entorno no carga audio")
        self.win.player.setPosition(1500)
        pump(450)
        self.assertFalse(self.win.view.has_video)
        self.assertEqual(self.win.view.shown_text(), "Hola.")

    def test_subtitles_toggle_and_font_size(self):
        self.win.set_transcript(PLAYER_SEGS, SPEAKERS)
        self.win.view.set_subtitle("Hola")
        self.assertEqual(self.win.view.shown_text(), "Hola")
        self.win.btn_subs.click()
        self.assertEqual(self.win.view.shown_text(), "")
        self.win.btn_subs.click()
        self.assertEqual(self.win.view.shown_text(), "Hola")
        before = self.win.view.text.font().pixelSize()
        self.win.view.set_scale(self.win.view.scale_factor + 0.3)
        self.assertGreater(self.win.view.text.font().pixelSize(), before)

    # ---- edicion en directo ----
    def _edit_ready(self, segs=None):
        """Reproductor con panel de edicion visible, colocado en 1 s (frase 1)."""
        if not load_media(self.win, self.video, [dict(s) for s in (segs or PLAYER_SEGS)], SPEAKERS):
            self.skipTest("este entorno no carga vídeo")
        self.events = []
        self.win.edited.connect(self.events.append)
        self.win.btn_edit.click()
        self.win.player.setPosition(1000)
        pump(500)

    def test_edit_panel_follows_the_phrase_being_played(self):
        self._edit_ready()
        self.assertTrue(self.win.panel.isVisible())
        self.assertEqual(self.win.txt.toPlainText(), "Buenos días a todos.")
        self.assertEqual(self.win.cmb_speaker.currentData(), 0)
        self.assertIn("00:00:00 – 00:00:02", self.win.lbl_when.text())
        self.win.player.setPosition(2700)                      # hueco entre frases
        pump(500)
        self.assertIn("No hay ninguna frase", self.win.lbl_when.text())
        self.assertFalse(self.win.btn_del.isEnabled())

    def test_edit_text_live_changes_the_subtitle(self):
        self._edit_ready()
        self.win.txt.setPlainText("Texto  corregido\nen directo.")
        self.assertIn("●", self.win.btn_save.text())            # hay cambios sin guardar
        self.win._save_text()
        self.assertEqual(self.win.segments[0]["text"], "Texto corregido en directo.")
        self.assertIn("Texto corregido en directo.", self.win.track.at(1.0).replace("\n", " "))
        self.assertEqual(self.events, ["fields"])
        self.assertNotIn("●", self.win.btn_save.text())

    def test_change_speaker_live_and_with_keys(self):
        self._edit_ready()
        self.win._assign_speaker(1)
        self.assertEqual(self.win.segments[0]["speaker"], 1)
        self.assertTrue(self.win.track.at(1.0).startswith("Luis:"))
        self.win.cmb_speaker.setCurrentIndex(0)
        self.win._speaker_chosen(0)
        self.assertIsNone(self.win.segments[0]["speaker"])
        self.assertEqual(self.events.count("fields"), 2)

    def test_add_missing_phrase_where_voices_overlap(self):
        self._edit_ready()
        self.win.player.setPosition(5500)                        # despues de la ultima frase
        pump(500)
        self.win._start_new()
        self.assertEqual(self.win.player.playbackState(), QMediaPlayer_PAUSED())
        self.win.cmb_speaker.setCurrentIndex(3)                  # «3 · Hablante 3» (distinto del anterior: se nombra en el subtítulo)
        self.win.txt.setPlainText("Sí, claro.")
        self.win._save_text()
        self.assertEqual(len(self.win.segments), 3)
        new = self.win.segments[-1]
        self.assertEqual((round(new["start"], 1), new["text"], new["speaker"]), (5.5, "Sí, claro.", 2))
        self.assertEqual(self.events, ["structure"])
        self.assertIn("Hablante 3: Sí, claro.", self.win.track.at(5.6).replace("\n", " "))

    def test_new_phrase_does_not_run_into_the_next_one(self):
        self._edit_ready()
        self.win.player.setPosition(2700)
        pump(450)
        self.win._start_new()
        a, b = self.win._new
        self.assertLessEqual(b, 3.0 + 1e-6)                      # la siguiente frase empieza en 3,0 s

    def test_delete_phrase_asks_first(self):
        self._edit_ready()
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
        self.win._delete_current()
        self.assertEqual(len(self.win.segments), 2)
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
        self.win._delete_current()
        self.assertEqual(len(self.win.segments), 1)
        self.assertEqual(self.events, ["structure"])
        self.assertEqual(self.win.track.at(1.0), "")

    def test_previous_and_next_phrase_buttons(self):
        self._edit_ready()
        self.win._jump(1)
        pump(500)
        self.assertEqual(self.win.txt.toPlainText(), "Hoy revisamos el presupuesto.")
        self.win._jump(-1)
        pump(500)
        self.assertEqual(self.win.txt.toPlainText(), "Buenos días a todos.")

    def test_standalone_player_saves_edits_but_linked_one_leaves_it_to_the_main_window(self):
        d = Path(tempfile.mkdtemp(prefix="pl2_", dir=_TMP))
        media = str(d / "clase.mp4")
        shutil.copy(self.video, media)
        project.save_session(media, SPEAKERS, [dict(s) for s in PLAYER_SEGS])
        load_media(self.win, media)
        self.win.btn_edit.click()
        self.win.player.setPosition(1000)
        pump(600)
        self.win.txt.setPlainText("Corregido sin ventana principal")
        self.win._save_text()
        self.assertEqual(project.load_session(media)[1][0]["text"], "Corregido sin ventana principal")   # guardado solo
        self.win.owner_path = media                              # ahora «pertenece» a la ventana principal
        self.win.txt.setPlainText("Esto lo guarda la ventana principal")
        self.win._save_text()
        self.assertEqual(project.load_session(media)[1][0]["text"], "Corregido sin ventana principal")

    def test_seek_bar_jumps_where_you_click_and_follows_dragging(self):
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest
        if not load_media(self.win, self.video, [], SPEAKERS):
            self.skipTest("este entorno no carga vídeo")
        s = self.win.slider
        self.assertGreater(s.maximum(), 0)
        QTest.mouseClick(s, Qt.LeftButton, Qt.NoModifier, QPoint(int(s.width() * 0.5), s.height() // 2))
        pump(500)
        self.assertAlmostEqual(self.win.player.position() / s.maximum(), 0.5, delta=0.08)
        QTest.mouseClick(s, Qt.LeftButton, Qt.NoModifier, QPoint(int(s.width() * 0.9), s.height() // 2))
        pump(500)
        self.assertAlmostEqual(self.win.player.position() / s.maximum(), 0.9, delta=0.08)

    def test_fullscreen_hides_panel_and_controls_come_back_with_the_mouse(self):
        self.win.btn_edit.click()
        self.assertTrue(self.win.panel.isVisible())
        self.win.toggle_fullscreen()
        self.assertTrue(self.win.isFullScreen())
        self.assertFalse(self.win.panel.isVisible())
        self.win._poke_controls()
        self.assertTrue(self.win.controls.isVisible())
        self.assertTrue(self.win._hide_controls.isActive())      # se esconderan solos si se esta reproduciendo
        self.win.exit_fullscreen()
        self.assertTrue(self.win.controls.isVisible())
        self.assertTrue(self.win.panel.isVisible())              # el panel vuelve como estaba

    def test_without_transcript_it_says_so_and_with_saved_one_it_loads_it(self):
        d = Path(tempfile.mkdtemp(prefix="pl_", dir=_TMP))
        media = str(d / "clase.mp4")
        shutil.copy(self.video, media)
        self.win.open_media(media)
        self.assertIn("aún no está transcrito", self.win.info.text())
        project.save_session(media, SPEAKERS, PLAYER_SEGS)          # transcripción guardada junto al archivo
        self.win.open_media(media)
        self.assertEqual(self.win.info.text(), "2 subtítulos")
        self.assertEqual(self.win.track.at(1.0).replace("\n", " "), "Ana: Buenos días a todos.")


class ErrorLogTests(unittest.TestCase):
    def test_unhandled_errors_are_written_to_the_log_and_announced(self):
        import threading
        from lector_audios import errorlog
        old_hook, old_thread_hook = sys.excepthook, threading.excepthook
        msgs = []
        errorlog.install(msgs.append)
        try:
            try:
                raise ValueError("fallo de prueba 12345")
            except ValueError:
                sys.excepthook(*sys.exc_info())
        finally:
            sys.excepthook, threading.excepthook = old_hook, old_thread_hook
        self.assertIn("fallo de prueba 12345", errorlog.log_path().read_text(encoding="utf-8"))
        self.assertTrue(msgs and "errores.log" in msgs[0])

    def test_clustering_threshold_is_the_measured_one(self):
        from lector_audios import diarizer
        self.assertEqual(diarizer.CLUSTER_THRESHOLD, 0.8)


class OverlapTests(unittest.TestCase):
    def test_analyze_main_and_also_speakers(self):
        from lector_audios.diarizer import analyze
        segs = [{"start": 0, "end": 4, "text": "a", "speaker": None}, {"start": 5, "end": 9, "text": "b", "speaker": None},
                {"start": 10, "end": 12, "text": "c", "speaker": None}, {"start": 20, "end": 21, "text": "(s)", "speaker": None, "silence": True}]
        turns = [(0.0, 4.0, 5), (2.0, 4.0, 9), (5.0, 9.0, 9), (10.0, 10.2, 5)]
        mains, alsos, n = analyze(segs, turns)
        self.assertEqual(mains, [0, 1, 0, None])      # la voz 5 es la primera en hablar -> Hablante 1
        self.assertEqual(alsos, [[1], [], [], []])               # el 2º hablante se pisa 2 s en la 1ª frase; 0,2 s no cuentan
        self.assertEqual(n, 2)

    def test_also_survives_save_and_load_and_names_subtitles(self):
        from lector_audios import subtitles
        segs = [{"start": 0.0, "end": 4.0, "text": "Buenos días.", "speaker": 0, "also": [1, 2]},
                {"start": 5.0, "end": 8.0, "text": "Sí.", "speaker": 1}]
        back = textfile.loads(textfile.dumps("a.mp3", "2026-12-06T10:00:00", False, False, SPEAKERS, segs))["segments"]
        self.assertEqual([(s["speaker"], s.get("also")) for s in back], [(0, [1, 2]), (1, None)])
        self.assertEqual(subtitles.build_cues(back, SPEAKERS)[0][2], "Ana + Luis + Hablante 3: Buenos días.")
        self.assertEqual(subtitles.build_cues(back, SPEAKERS)[1][2], "Luis: Sí.")


class ProgressTests(unittest.TestCase):
    def test_eta_and_countdown_format(self):
        from lector_audios.progress_ui import eta_seconds, format_remaining
        self.assertIsNone(eta_seconds(2, 50))                       # aun es pronto para estimar
        self.assertIsNone(eta_seconds(60, 1))
        self.assertIsNone(eta_seconds(60, 100))
        self.assertEqual(eta_seconds(30, 50), 30)
        self.assertEqual(eta_seconds(120, 40), 180)                 # 120 s al 40 % -> faltan 180 s
        self.assertEqual(eta_seconds(60, 50, start=40), 300)        # se continuo desde el 40 %: 10 % en 60 s
        self.assertIsNone(eta_seconds(60, 41, start=40))
        self.assertEqual(format_remaining(200), "3:20")
        self.assertEqual(format_remaining(45), "0:45")
        self.assertEqual(format_remaining(3725), "1:02:05")
        self.assertEqual(format_remaining(-3), "0:00")

    def test_card_counts_down_and_shows_percentage(self):
        import time
        from lector_audios.progress_ui import ProgressCard
        parent = QWidget()
        parent.resize(900, 500)
        card = ProgressCard(parent)
        card.begin("Transcribiendo", cancel=lambda: None)
        self.assertEqual(card.countdown.text(), "Preparando…")
        self.assertEqual(card.pct.text(), "…")
        card._t0 -= 120                                             # «llevamos 2 min»
        card.set_percent(40)
        self.assertEqual(card.pct.text(), "40 %")                   # porcentaje visible
        self.assertEqual(card.countdown.text(), "Quedan 3:00")      # 120 s al 40 % -> 180 s
        card._eta_t -= 30                                           # pasan 30 s sin nuevo dato: la cuenta atras BAJA sola
        card._tick()
        self.assertEqual(card.countdown.text(), "Quedan 2:30")
        card._eta_t -= 1000                                         # se acaba el tiempo estimado pero aun no termino
        card._tick()
        self.assertEqual(card.countdown.text(), "Terminando…")
        self.assertNotIn("Llevas", card.hint.text() + card.countdown.text() + card.message.text())
        card.finish()
        self.assertGreater(time.time(), 0)

    def test_countdown_is_smoothed_not_jumpy(self):
        from lector_audios.progress_ui import ProgressCard
        parent = QWidget()
        card = ProgressCard(parent)
        card.begin("Transcribiendo")
        card._t0 -= 100
        card.set_percent(50)                                        # estimacion: 100 s
        first = card.remaining()
        card._t0 -= 100                                             # un dato muy distinto (parece que va muy lento)
        card.set_percent(51)
        second = card.remaining()
        self.assertLess(abs(second - first), 0.5 * abs(100 * 49 / 51 * 2 - first))   # no salta a la estimacion nueva de golpe
        card.finish()


class SearchTests(unittest.TestCase):
    def test_accents_case_and_phrase(self):
        t = "La Canción del PRESUPUESTO, la cancion final."
        self.assertEqual([t[a:b] for a, b in search.find_ranges(t, search.normalize("CANCIÓN"))], ["Canción", "cancion"])
        self.assertEqual([t[a:b] for a, b in search.find_ranges(t, search.normalize("del presupuesto"))], ["del PRESUPUESTO"])
        self.assertEqual(search.find_ranges(t, ""), [])


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="aud_", dir=_TMP))
        self.audio = str(self.dir / "reunión.wav")
        shutil.copy(FIX / "prueba.wav", self.audio)

    def test_session_next_to_audio_is_plain_text(self):
        project.save_session(self.audio, SPEAKERS, SEGS)
        p = project.session_path(self.audio)
        self.assertTrue(p.name.endswith(".recuperable.txt"))
        self.assertTrue(p.read_text(encoding="utf-8").startswith("# Scriba"))
        speakers, segs = project.load_session(self.audio)
        self.assertEqual(len(segs), len(SEGS))
        self.assertEqual(speakers[0], "Ana")

    def test_copy_from_before_rename_still_loads(self):
        """Las copias guardadas cuando la app se llamaba «Lector de audios» se siguen recuperando."""
        from lector_audios import textfile
        old = textfile.dumps("x.wav", "2026-12-01 10:00", False, False, SPEAKERS, SEGS).replace(
            "# Scriba · ", "# Lector de audios · ", 1)
        self.assertTrue(old.startswith("# Lector de audios"))
        data = textfile.loads(old)
        self.assertEqual(len(data["segments"]), len([s for s in SEGS if not s.get("silence")]))
        with self.assertRaises(ValueError):
            textfile.loads("# Otro programa\n[00:00:00.00 - 00:00:01.00] (#1) Ana: hola\n")

    def test_copy_from_sonora_still_loads(self):
        """Las copias guardadas cuando se llamaba «Sonora» se siguen recuperando."""
        from lector_audios import textfile
        old = textfile.dumps("x.wav", "2026-12-01 10:00", False, False, SPEAKERS, SEGS).replace("# Scriba · ", "# Sonora · ", 1)
        self.assertTrue(old.startswith("# Sonora"))
        self.assertEqual(len(textfile.loads(old)["segments"]), len([s for s in SEGS if not s.get("silence")]))

    def test_unfinished_mark_survives_saves_that_do_not_know_it(self):
        project.save_session(self.audio, SPEAKERS, SEGS, complete=False)
        self.assertIs(project.session_complete(self.audio), False)
        project.save_session(self.audio, SPEAKERS, SEGS)          # p. ej. al guardar desde el reproductor
        self.assertIs(project.session_complete(self.audio), False)
        recovery.write(self.audio, SPEAKERS, SEGS, complete=False)
        recovery.write(self.audio, SPEAKERS, SEGS)
        self.assertIs(recovery.get(self.audio)["complete"], False)

    def test_legacy_json_session_still_loads(self):
        import json
        (self.dir / "reunión.wav.transcripcion.json").write_text(json.dumps(
            {"audio": "x", "speakers": ["A", "B"], "segments": [{"start": 0, "end": 2, "text": "vieja", "speaker": 1}]}),
            encoding="utf-8")
        speakers, segs = project.load_session(self.audio)
        self.assertEqual(segs[0]["text"], "vieja")
        self.assertEqual(len(speakers), 9)

    def test_recovery_lifecycle(self):
        path = recovery.write(self.audio, SPEAKERS, SEGS, exported=False)
        self.assertEqual(path.suffix, ".txt")
        self.assertTrue(any(e["audio_name"] == "reunión.wav" for e in recovery.pending()))
        recovery.update_flags(str(path), exported=True)
        self.assertFalse(any(e["audio_name"] == "reunión.wav" for e in recovery.pending()))
        self.assertTrue(recovery.get(self.audio)["exported"])
        recovery.delete(str(path))
        self.assertIsNone(recovery.get(self.audio))

    def test_recovery_reads_legacy_json(self):
        import json
        legacy = recovery.folder() / "antigua_deadbeef.json"
        legacy.write_text(json.dumps({"audio": "C:/x/vieja.mp3", "saved_at": "2026-01-01T10:00:00", "exported": False,
                                      "offered": False, "speakers": SPEAKERS, "segments": SEGS}), encoding="utf-8")
        self.assertTrue(any(e["audio_name"] == "vieja.mp3" for e in recovery.list_entries()))
        recovery.delete(str(legacy))


class PathsTests(unittest.TestCase):
    def test_download_dir_falls_back_when_not_writable(self):
        orig = paths._writable
        try:
            paths._writable = lambda d: False if d == paths.bundled_models_dir() else orig(d)
            self.assertEqual(paths.download_dir(), paths.user_models_dir())
        finally:
            paths._writable = orig

    def test_small_model_is_bundled(self):
        if not paths.model_installed("small"):
            self.skipTest("modelo small no instalado")
        self.assertEqual(paths.model_root("small"), paths.bundled_models_dir())


class AudioTests(unittest.TestCase):
    def test_leading_offset_is_respected(self):
        off = audio_io.leading_offset(str(FIX / "offset40.m4a"))
        self.assertAlmostEqual(off, 0.0, delta=0.1)       # el contenedor entero empieza en 40: sin desfase entre pistas
        sig, _ = audio_io.load_audio(str(FIX / "prueba.wav"))
        self.assertAlmostEqual(len(sig) / 16000, 10.4, delta=0.2)

    def test_unfix_undoes_fix(self):
        tl = audio_io.Timeline(31.0, 0.999)
        for t in (0.0, 10.0, 31.0, 100.0, 3000.0):
            self.assertAlmostEqual(tl.unfix(tl.fix(t)), t, places=6)

    def test_timestamp_drift_is_detected_and_corrected(self):
        _sig, tl = audio_io.load_audio(str(FIX / "deriva.m4a"))   # sellos de tiempo un 0,5 % mas cortos que las muestras
        self.assertAlmostEqual(tl.scale, 0.9955, delta=0.001)
        self.assertAlmostEqual(tl.fix(100.0), 99.55, delta=0.1)

    def test_normal_files_get_no_correction(self):
        for name in ("prueba.wav", "video_prueba.mp4", "offset40.m4a", "dialogo.wav", "ingles.wav"):
            _sig, tl = audio_io.load_audio(str(FIX / name))
            self.assertEqual(tl.scale, 1.0, name)

    def test_timeline_fix_matches_what_was_measured_on_a_real_video(self):
        tl = audio_io.Timeline(offset=31.16, scale=0.998936)       # video de 55 min: se midio +3,42 s sin corregir a los 3253,4 s
        self.assertEqual(tl.fix(10.0), 10.0)                        # antes de que empiece el audio: no se toca
        self.assertEqual(tl.fix(31.16), 31.16)
        self.assertAlmostEqual(tl.fix(3253.40), 3249.98, delta=0.05)
        self.assertAlmostEqual(tl.fix(900.92), 899.99, delta=0.05)

    def test_no_offset_for_plain_wav(self):
        self.assertEqual(audio_io.leading_offset(str(FIX / "prueba.wav")), 0.0)


class DiarizerTests(unittest.TestCase):
    def test_assign_by_overlap_and_order_of_appearance(self):
        segs = [{"start": 0, "end": 4, "text": "a", "speaker": None}, {"start": 5, "end": 9, "text": "b", "speaker": None},
                {"start": 10, "end": 14, "text": "c", "speaker": None}, {"start": 30, "end": 31, "text": "sin voz cerca", "speaker": None},
                {"start": 15, "end": 20, "text": "(s)", "speaker": None, "silence": True}]
        turns = [(0.1, 3.9, 7), (5.1, 8.9, 3), (10.0, 13.9, 7)]
        out, n = assign_speakers(segs, turns)
        self.assertEqual(out, [0, 1, 0, None, None])      # el primero en hablar es el 0, aunque su id interno sea 7
        self.assertEqual(n, 2)

    def test_assign_caps_at_nine(self):
        segs = [{"start": i * 2, "end": i * 2 + 1.5, "text": "x", "speaker": None} for i in range(11)]
        turns = [(i * 2, i * 2 + 1.5, i) for i in range(11)]
        out, n = assign_speakers(segs, turns)
        self.assertEqual(max(out), 8)
        self.assertEqual(n, 11)

    def test_real_models_find_two_voices(self):
        if not paths.diarization_models():
            self.skipTest("modelos de hablantes no instalados")
        sig, _ = audio_io.load_audio(str(FIX / "dialogo.wav"))
        turns = diarize(sig, 0, None)
        self.assertEqual(len({t[2] for t in turns}), 2)


def wait_for(thread, ms=180000):
    if not thread.isRunning():
        return
    loop = QEventLoop()
    thread.finished.connect(loop.quit)
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


class DiarizeProcessTests(unittest.TestCase):
    """La deteccion de hablantes va en un PROCESO aparte: sherpa-onnx retiene el GIL y, en un hilo, la ventana se
    quedaba sin responder (medido: 1-2 s con el audio de prueba, ~7-20 s con 2 minutos)."""

    def run_worker(self, audio, ticks=None):
        from lector_audios.diarizer import DiarizeWorker
        w = DiarizeWorker(str(audio), 0, 0)
        got = {"progress": [], "turns": None, "error": None, "finished": 0}
        w.progress.connect(got["progress"].append)
        w.finished_ok.connect(lambda t: got.update(turns=t))
        w.failed.connect(lambda m: got.update(error=m))
        w.finished.connect(lambda: got.update(finished=got["finished"] + 1))
        gaps, last = [], [time.perf_counter()]
        timer = QTimer()
        timer.setInterval(50)

        def tick():
            now = time.perf_counter()
            gaps.append(now - last[0])
            last[0] = now
        timer.timeout.connect(tick)
        timer.start()
        w.start()
        got["pid"] = w._proc.processId() if w._proc else 0
        got["workdir"] = w._workdir
        wait_for(w)
        APP.processEvents()
        timer.stop()
        got["max_gap"] = max(gaps) if gaps else 0.0
        return w, got

    def test_detects_in_another_process_without_freezing_the_window(self):
        if not paths.diarization_models():
            self.skipTest("modelos de hablantes no instalados")
        w, got = self.run_worker(FIX / "dialogo.wav")
        self.assertIsNone(got["error"])
        self.assertTrue(got["pid"] and got["pid"] != os.getpid(), "debe ir en otro proceso")
        self.assertLess(got["max_gap"], 0.6, "la ventana no puede quedarse parada (en un hilo eran >1 s)")
        sig, _ = audio_io.load_audio(str(FIX / "dialogo.wav"))
        expected = diarize(sig, 0, None)
        self.assertEqual(len(got["turns"]), len(expected))
        for (s1, e1, k1), (s2, e2, k2) in zip(got["turns"], expected):
            self.assertAlmostEqual(s1, s2, places=3)
            self.assertAlmostEqual(e1, e2, places=3)
            self.assertEqual(k1, k2)
        self.assertEqual(len({t[2] for t in got["turns"]}), 2)
        self.assertEqual(got["progress"][-1], 100)
        self.assertEqual(got["progress"], sorted(got["progress"]), "el avance nunca retrocede")
        self.assertEqual(got["finished"], 1)
        self.assertFalse(w.isRunning())
        self.assertFalse(got["workdir"].exists(), "la carpeta temporal de la deteccion se quita al acabar")

    def test_cancel_stops_the_process_and_stays_silent(self):
        if not paths.diarization_models():
            self.skipTest("modelos de hablantes no instalados")
        from lector_audios.diar_child import parent_alive
        from lector_audios.diarizer import DiarizeWorker
        w = DiarizeWorker(str(FIX / "dialogo.wav"), 0, 0)
        got = {"ok": 0, "failed": 0, "finished": 0}
        w.finished_ok.connect(lambda _t: got.update(ok=got["ok"] + 1))
        w.failed.connect(lambda _m: got.update(failed=got["failed"] + 1))
        w.finished.connect(lambda: got.update(finished=got["finished"] + 1))
        w.start()
        pid, workdir = w._proc.processId(), w._workdir
        self.assertTrue(w.isRunning() and parent_alive(pid))
        w.cancel()
        self.assertTrue(w.wait(15000))
        APP.processEvents()
        self.assertEqual(got, {"ok": 0, "failed": 0, "finished": 1})
        self.assertFalse(w.isRunning())
        self.assertFalse(parent_alive(pid), "el proceso tiene que haber muerto")
        self.assertFalse(workdir.exists())

    def test_failure_comes_back_in_spanish(self):
        w, got = self.run_worker(FIX / "no_existe.wav")
        self.assertIsNone(got["turns"])
        self.assertIn("No se pudo leer el audio", got["error"])
        self.assertIn("Detalle técnico", got["error"])
        self.assertEqual(got["finished"], 1)
        self.assertFalse(got["workdir"].exists())

    def test_a_process_that_dies_without_a_word_is_reported(self):
        from lector_audios import diarizer
        original = diarizer.child_command
        diarizer.child_command = lambda: (sys.executable, ["-c", "import sys; sys.exit(7)"])
        try:
            w, got = self.run_worker(FIX / "dialogo.wav")
        finally:
            diarizer.child_command = original
        self.assertIsNone(got["turns"])
        self.assertIn("se cerró de forma inesperada (código 7)", got["error"])

    def test_a_program_that_cannot_start_is_reported(self):
        from lector_audios import diarizer
        original = diarizer.child_command
        diarizer.child_command = lambda: (str(Path(_TMP) / "no_existe.exe"), [])
        try:
            w, got = self.run_worker(FIX / "dialogo.wav")
        finally:
            diarizer.child_command = original
        self.assertIn("No se pudo iniciar el proceso", got["error"])
        self.assertEqual(got["finished"], 1)
        self.assertFalse(w.isRunning())

    def test_child_gives_up_when_the_app_is_gone(self):
        """Si la app muere (o se cierra a la fuerza), el proceso de deteccion no se queda gastando CPU."""
        import subprocess
        from lector_audios.diar_child import EXIT_ORPHAN, parent_alive
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        self.assertFalse(parent_alive(dead.pid))
        self.assertTrue(parent_alive(os.getpid()))
        work = Path(tempfile.mkdtemp(dir=_TMP))
        done = subprocess.run([sys.executable, str(ROOT / "main.py"), "--diarize-child", str(FIX / "dialogo.wav"),
                               str(work), "0", "0", str(dead.pid)], timeout=60)
        self.assertEqual(done.returncode, EXIT_ORPHAN)
        self.assertFalse((work / "result.json").exists())

    def test_child_stops_midway_when_the_app_dies(self):
        if not paths.diarization_models():
            self.skipTest("modelos de hablantes no instalados")
        import subprocess
        import wave

        from lector_audios.diar_child import EXIT_ORPHAN
        with wave.open(str(FIX / "dialogo.wav")) as src:
            rate, frames = src.getframerate(), src.readframes(src.getnframes())
        long_wav = Path(_TMP) / "largo.wav"
        with wave.open(str(long_wav), "wb") as dst:               # el dialogo repetido 4 veces: ~105 s
            dst.setnchannels(1)
            dst.setsampwidth(2)
            dst.setframerate(rate)
            dst.writeframes(frames * 4)
        helper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])   # hace de «app»
        work = Path(tempfile.mkdtemp(dir=_TMP))
        child = subprocess.Popen([sys.executable, str(ROOT / "main.py"), "--diarize-child", str(long_wav),
                                  str(work), "0", "0", str(helper.pid)])
        try:
            deadline = time.time() + 60
            while not (work / "progress.txt").exists() and time.time() < deadline:     # ya esta analizando
                time.sleep(0.2)
            self.assertTrue((work / "progress.txt").exists(), "el proceso no llego a empezar")
            helper.kill()
            helper.wait()
            self.assertEqual(child.wait(timeout=60), EXIT_ORPHAN)
            self.assertFalse((work / "result.json").exists())
        finally:
            for proc in (helper, child):
                if proc.poll() is None:
                    proc.kill()


class TranscriptionTests(unittest.TestCase):
    def test_small_model_transcribes_offline(self):
        if not paths.model_installed("small"):
            self.skipTest("modelo small no instalado")
        from lector_audios.transcriber import TranscribeWorker
        got = []
        w = TranscribeWorker(str(FIX / "prueba.wav"), "small")
        w.segment.connect(lambda a, b, t: got.append((a, b, t)))
        w.start()
        wait_for(w)
        self.assertTrue(got, "no se transcribió nada")
        self.assertIn("presupuesto", " ".join(t for _a, _b, t in got).lower())

    def test_resume_only_transcribes_the_rest(self):
        if not paths.model_installed("small"):
            self.skipTest("modelo small no instalado")
        from lector_audios.transcriber import TranscribeWorker

        def run(**kw):
            got = []
            w = TranscribeWorker(str(FIX / "prueba.wav"), "small", **kw)
            w.segment.connect(lambda a, b, t: got.append((a, b, t)))
            w.start()
            wait_for(w)
            return got

        full = run()
        self.assertGreaterEqual(len(full), 2)
        cut = full[0][1]                                            # donde acaba la primera frase
        rest = run(start_at=cut, prompt=full[0][2])
        self.assertTrue(rest)
        self.assertTrue(all(a >= cut - 0.01 for a, _b, _t in rest), rest)
        self.assertNotIn(full[0][2].lower()[:20], " ".join(t for *_x, t in rest).lower())

    def _run(self, audio, **kw):
        from lector_audios.transcriber import TranscribeWorker
        got = []
        w = TranscribeWorker(str(FIX / audio), "small", **kw)
        w.segment.connect(lambda a, b, t: got.append(t))
        w.start()
        wait_for(w)
        return " ".join(got).lower()

    def test_english_audio_with_english_or_auto_language(self):
        if not paths.model_installed("small"):
            self.skipTest("modelo small no instalado")
        self.assertIn("budget", self._run("ingles.wav", language="en"))
        self.assertIn("budget", self._run("ingles.wav", language=None))       # detectar solo

    def test_translate_spanish_audio_to_english(self):
        if not paths.model_installed("small"):
            self.skipTest("modelo small no instalado")
        text = self._run("prueba.wav", language="es", task="translate")
        self.assertIn("budget", text)
        self.assertNotIn("presupuesto", text)


class WindowTests(unittest.TestCase):
    def setUp(self):
        from lector_audios.ui import MainWindow
        self.dir = Path(tempfile.mkdtemp(prefix="win_", dir=_TMP))
        self.audio = str(self.dir / "reunion.wav")
        shutil.copy(FIX / "dialogo.wav", self.audio)
        self.w = MainWindow({"theme": "light", "welcome_done": True})
        self.w.show()
        self.w.audio_path = self.audio
        self.w.duration_ms = 75000

    def tearDown(self):
        self.w.dirty = False
        self.w.close()

    def fill(self):
        for a, b, t in [(40.0, 46.0, "Buenos días a todos."), (46.0, 50.0, "Seguimos con el orden del día."),
                        (63.0, 70.0, "Ya estamos de vuelta.")]:
            self.w._on_segment(a, b, t)
        self.w.stack.setCurrentIndex(1)
        self.w._update_save_state()

    def test_silence_rows(self):
        self.fill()
        self.w._rebuild_silences()
        kinds = [("S" if s.get("silence") else "F", round(s["start"]), round(s["end"])) for s in self.w.segments]
        self.assertEqual(kinds, [("S", 0, 40), ("F", 40, 46), ("F", 46, 50), ("S", 50, 63), ("F", 63, 70), ("S", 70, 75)])
        self.assertEqual(self.w.table.item(0, 2).text(), "Silencio · 40 s")
        self.w.silence_box.setCurrentIndex(self.w.silence_box.findData(10))
        self.assertEqual([round(s["end"] - s["start"]) for s in self.w.segments if s.get("silence")], [40, 13])
        self.w.silence_box.setCurrentIndex(self.w.silence_box.findData(0))
        self.assertFalse(any(s.get("silence") for s in self.w.segments))

    def test_assign_skips_silence_and_search_ignores_it(self):
        self.fill()
        self.w._rebuild_silences()
        self.w.table.selectRow(0)
        self.w.assign_speaker(0)
        self.assertIsNone(self.w.segments[0]["speaker"])
        self.w.table.selectRow(1)
        self.w.assign_speaker(0)
        self.assertEqual(self.w.segments[1]["speaker"], 0)
        self.assertEqual(self.w.table.currentRow(), 2)
        self.w.toggle_search()
        self.w.search_edit.setText("silencio")
        self.assertEqual(self.w.match_rows, [])
        self.w.search_edit.setText("orden del día")
        self.assertEqual(self.w.match_rows, [2])
        self.w.close_search()

    def test_export_txt_and_odt_and_open_folder_target(self):
        self.fill()
        self.w.segments[1]["speaker"] = 0
        self.w.segments[2]["speaker"] = 0
        stem = str(self.dir / "informe")
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (stem, "Documento de texto OpenDocument (*.odt)"))
        pick_export(".odt")
        self.assertTrue(self.w.export_transcript())
        self.assertTrue((self.dir / "informe.odt").exists())
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (stem + ".txt", "Texto (*.txt)"))
        pick_export(".txt")
        self.assertTrue(self.w.export_transcript())
        lines = (self.dir / "informe.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[:2], ["[00:00:40 - 00:00:46] Hablante 1: Buenos días a todos.",
                                     "[00:00:46 - 00:00:50] Hablante 1: Seguimos con el orden del día."])
        pick_export(".txt", times="block")                         # la otra opcion: intervenciones unidas
        self.assertTrue(self.w.export_transcript())
        self.assertIn("[00:00:40 - 00:00:50] Hablante 1: Buenos días a todos. Seguimos",
                      (self.dir / "informe.txt").read_text(encoding="utf-8"))
        self.assertFalse(self.w.dirty)

    def test_export_word_and_pdf_without_times_is_remembered(self):
        self.fill()
        stem = str(self.dir / "acta")
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (stem, "Documento de Word (*.docx)"))
        pick_export(".docx", times="none")
        self.assertTrue(self.w.export_transcript())
        with zipfile.ZipFile(self.dir / "acta.docx") as z:
            doc = z.read("word/document.xml").decode("utf-8")
        self.assertIn("Buenos días a todos.", doc)
        self.assertNotIn("00:00:40", doc)
        self.assertEqual((self.w.prefs["export_format"], self.w.prefs["export_timing"]), (".docx", "none"))
        self.assertNotIn("export_times", self.w.prefs)
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (stem, "PDF (*.pdf)"))
        pick_export(".pdf")
        self.assertTrue(self.w.export_transcript())
        self.assertTrue((self.dir / "acta.pdf").read_bytes().startswith(b"%PDF"))

    def test_open_folder_points_at_the_file(self):
        import lector_audios.shell as sh
        shown = []
        sh_reveal, sh.reveal = sh.reveal, shown.append
        try:
            self.w.open_folder()                                   # sin exportar: el audio
            self.fill()
            QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(self.dir / "notas"), "Texto (*.txt)"))
            pick_export(".txt")
            self.w.export_transcript()
            self.w.open_folder()                                   # despues: lo exportado
        finally:
            sh.reveal = sh_reveal
        self.assertEqual([Path(x).name for x in shown], ["reunion.wav", "notas.txt"])

    def test_unfinished_transcription_offers_to_continue(self):
        self.fill()                                                # frases hasta 1:10
        self.w.transcript_complete = False
        self.w._refresh_transcribe_button()
        self.assertEqual(self.w.btn_transcribe.text().strip(), "Continuar transcripción")
        asked = []
        self.w._ask_resume = lambda: (asked.append(1), None)[1]    # el usuario cancela
        self.w.start_transcription()
        self.assertTrue(asked)
        self.assertIsNone(self.w.worker)
        self.assertEqual(self.w._speech_count(), 3)                # no se ha borrado nada
        self.w.transcript_complete = True                          # terminada: se pregunta si reemplazar
        self.w._refresh_transcribe_button()
        self.assertEqual(self.w.btn_transcribe.text().strip(), "Transcribir")
        replaced = []
        QMessageBox.question = staticmethod(lambda *a, **k: (replaced.append(1), QMessageBox.No)[1])
        self.w.start_transcription()
        self.assertTrue(replaced)

    def test_old_copy_without_mark_is_unfinished_if_the_end_is_missing(self):
        self.fill()                                                # llega a 1:10
        self.w.transcript_complete = None
        self.w.duration_ms = 75000
        self.assertFalse(self.w._is_unfinished())                  # faltan 5 s: es el final
        self.w.duration_ms = 600000
        self.assertTrue(self.w._is_unfinished())                   # faltan casi 9 min

    def test_continue_keeps_what_there_was_and_adds_the_rest(self):
        if not paths.model_installed("small"):
            self.skipTest("modelo small no instalado")
        self.w.duration_ms = 26400
        self.w._on_segment(0.5, 6.0, "Frase ya revisada.")
        self.w.segments[0]["speaker"] = 1
        self.w.transcript_complete = False
        self.w._ask_resume = lambda: "resume"
        self.w.start_transcription()
        self.assertEqual(self.w.worker.start_at, 6.0)
        wait_for(self.w.worker)
        APP.processEvents()
        speech = [x for x in self.w.segments if not x.get("silence")]
        self.assertEqual((speech[0]["text"], speech[0]["speaker"]), ("Frase ya revisada.", 1))
        self.assertGreater(len(speech), 1)
        self.assertTrue(all(x["start"] >= 5.99 for x in speech[1:]))
        self.assertIs(self.w.transcript_complete, True)
        self.assertEqual(self.w.btn_transcribe.text().strip(), "Transcribir")
        self.assertIs(project.session_complete(self.audio), True)

    def test_close_asks_and_keeps_recovery_copy(self):
        self.fill()
        self.w._changed()

        def click(label):
            for wd in QApplication.topLevelWidgets():
                if isinstance(wd, QMessageBox) and wd.isVisible():
                    for b in wd.buttons():
                        if b.text().replace("&", "") == label:
                            b.click()
                            return
        QTimer.singleShot(300, lambda: click("Cancelar"))
        self.assertFalse(self.w.close())
        self.assertTrue(self.w.isVisible())
        QTimer.singleShot(300, lambda: click("Cerrar"))
        self.assertTrue(self.w.close())
        entry = recovery.get(self.audio)
        self.assertIsNotNone(entry)
        self.assertEqual(entry["count"], 3)
        self.assertFalse(entry["exported"])

    def test_restore_from_recovery_entry(self):
        recovery.write(self.audio, SPEAKERS, SEGS, exported=False)
        self.w.restore_entry(recovery.get(self.audio))
        self.assertEqual(self.w._speech_count(), len(SEGS))
        self.assertEqual(self.w.speakers[0], "Ana")

    def test_models_dialog_and_selector(self):
        from lector_audios.models_ui import ModelsDialog, model_label
        self.assertIn("small", model_label("small"))
        self.assertEqual([self.w.model_box.itemData(i) for i in range(self.w.model_box.count())], ["small", "medium"])
        ModelsDialog(self.w)   # se construye sin errores
        asked = []
        QMessageBox.question = staticmethod(lambda p, t, msg, *a, **k: (asked.append(msg), QMessageBox.No)[1])
        if not paths.model_installed("medium"):
            self.fill()
            self.w.model_box.setCurrentIndex(1)
            self.w.start_transcription()
            self.assertTrue(asked and self.w.worker is None)

    def test_detect_speakers_button(self):
        if not paths.diarization_models():
            self.skipTest("modelos de hablantes no instalados")
        for a, b, t in [(0.0, 4.0, "uno"), (5.0, 9.7, "dos"), (10.7, 15.2, "tres"), (16.2, 21.0, "cuatro"), (22.0, 25.4, "cinco")]:
            self.w._on_segment(a, b, t)
        self.w.stack.setCurrentIndex(1)
        self.w._update_save_state()
        self.w.start_diarization()
        wait_for(self.w.diar_worker)
        APP.processEvents()
        self.assertEqual([s["speaker"] for s in self.w.segments if not s.get("silence")], [0, 1, 0, 1, 0])
        asked = []
        QMessageBox.question = staticmethod(lambda *a, **k: (asked.append(1), QMessageBox.No)[1])
        self.w.start_diarization()
        self.assertTrue(asked)   # pregunta antes de reemplazar marcas existentes

    def test_closing_while_detecting_stops_detection_at_once(self):
        if not paths.diarization_models():
            self.skipTest("modelos de hablantes no instalados")
        self.w.audio_path = str(FIX / "dialogo.wav")
        for a, b, t in [(0.0, 4.0, "uno"), (5.0, 9.7, "dos"), (10.7, 15.2, "tres")]:
            self.w._on_segment(a, b, t)
        self.w.stack.setCurrentIndex(1)
        self.w._update_save_state()
        self.w.start_diarization()
        self.assertTrue(self.w.diar_worker.isRunning())
        t0 = time.perf_counter()
        self.w._stop_worker()                       # lo que hace cerrar la ventana
        self.assertLess(time.perf_counter() - t0, 6, "antes habia que esperar a que acabase (hasta 60 s)")
        APP.processEvents()
        self.assertFalse(self.w.diar_worker.isRunning())
        self.assertEqual([s["speaker"] for s in self.w.segments if not s.get("silence")], [None, None, None])
        self.assertEqual(self.w.btn_detect.text().strip(), "Detectar")

    def test_detect_speakers_when_transcription_ends(self):
        if not (paths.model_installed("small") and paths.diarization_models()):
            self.skipTest("faltan modelos")
        self.w.chk_auto_detect.setChecked(True)
        self.w.model_box.setCurrentIndex(self.w.model_box.findData("small"))
        self.w.start_transcription()
        # Mientras transcribe NO detecta: sherpa-onnx retiene el GIL y las frases no salian hasta el final.
        self.assertTrue(self.w.worker.isRunning())
        self.assertFalse(self.w.diar_worker and self.w.diar_worker.isRunning(), "no debe detectar a la vez")
        wait_for(self.w.worker)
        APP.processEvents()                      # _worker_done lanza la deteccion
        self.assertIsNotNone(self.w.diar_worker, "debe detectar al terminar")
        wait_for(self.w.diar_worker)
        APP.processEvents()
        speakers = [s["speaker"] for s in self.w.segments if not s.get("silence")]
        self.assertTrue(speakers)
        # Whisper (forzado a español) descarta las frases en inglés de la 2ª voz del audio de prueba:
        # aquí solo se comprueba que todas las frases transcritas reciben hablante.
        self.assertNotIn(None, speakers)
        self.assertFalse(self.w.progress.isVisible())
        self.assertEqual(self.w.btn_detect.text().strip(), "Detectar")

    def test_open_player_from_main_window_and_follow_edits(self):
        self.fill()
        self.w.segments[1]["speaker"] = 0
        self.w.audio_path = str(FIX / "video_prueba.mp4")
        self.w.open_player()
        win = self.w.player_win
        self.assertIsNotNone(win)
        self.assertTrue(win.isVisible())
        self.assertEqual(len(win.track), 3)                       # las 3 frases, sin filas de silencio
        self.assertTrue(win.track.at(41.0).startswith("Hablante 1: Buenos días"))
        self.w.segments[1]["text"] = "Texto corregido."          # una edición se refleja en el reproductor
        self.w._refresh_player_window()
        self.assertIn("Texto corregido.", win.track.at(41.0))
        self.w.dirty = False                                      # sin cambios pendientes: no sale el aviso de cierre
        self.w.close()                                            # cerrar la app cierra el reproductor
        self.assertFalse(win.isVisible())

    def test_edits_in_the_player_flow_back_to_the_main_list(self):
        self.fill()
        self.w.silence_box.setCurrentIndex(self.w.silence_box.findData(0))      # sin filas de pausa: indices claros
        self.w.audio_path = str(FIX / "video_prueba.mp4")
        self.w.open_player()
        win = self.w.player_win
        # 1) corregir texto y hablante en el reproductor
        seg = win.segments[0]
        seg["text"] = "Corregido desde el reproductor."
        seg["speaker"] = 1
        win._finish_edit("fields")
        self.assertEqual(self.w.table.item(0, 2).text(), "Corregido desde el reproductor.")
        self.assertEqual(self.w.table.item(0, 1).text(), "Hablante 2")
        self.assertTrue(self.w.dirty)
        # 2) anadir una frase nueva
        win.segments.append({"start": 47.0, "end": 49.0, "text": "Sí.", "speaker": 0})
        win.segments.sort(key=lambda s: s["start"])
        win._finish_edit("structure")
        self.assertEqual([s["text"] for s in self.w.segments if not s.get("silence")][:3],
                         ["Corregido desde el reproductor.", "Seguimos con el orden del día.", "Sí."])
        self.assertEqual(self.w.table.rowCount(), len(self.w.segments))
        # 3) eliminar una
        win.segments.pop(0)
        win._finish_edit("structure")
        self.assertEqual(self.w._speech_count(), 3)
        self.w.dirty = False
        self.w.close()

    def test_editing_another_file_in_the_player_does_not_touch_the_main_list(self):
        self.fill()
        self.w.audio_path = str(FIX / "video_prueba.mp4")
        self.w.open_player()
        win = self.w.player_win
        before = [s["text"] for s in self.w.segments]
        other = str(Path(tempfile.mkdtemp(prefix="otro_", dir=_TMP)) / "otra.mp4")
        shutil.copy(FIX / "video_prueba.mp4", other)
        project.save_session(other, SPEAKERS, [{"start": 0.5, "end": 2.5, "text": "Otro archivo", "speaker": 0}])
        if not load_media(win, other):                              # el usuario abre OTRO archivo desde el reproductor
            self.skipTest("este entorno no carga vídeo")
        win.btn_edit.click()
        win.player.setPosition(1000)
        pump(600)
        win.txt.setPlainText("Cambiado en el otro archivo")
        win._save_text()
        self.assertEqual([s["text"] for s in self.w.segments], before)                      # la lista principal, intacta
        self.assertEqual(project.load_session(other)[1][0]["text"], "Cambiado en el otro archivo")   # y su archivo, guardado
        self.w.dirty = False
        self.w.close()

    def test_detection_marks_phrases_where_another_speaker_also_talks(self):
        self.fill()
        self.w.silence_box.setCurrentIndex(self.w.silence_box.findData(0))
        # voz 7 habla 40-46 s y la voz 3 se pisa de 43 a 46 s: la 1ª frase lleva marca «+2»
        turns = [(40.0, 46.0, 7), (43.0, 46.0, 3), (46.0, 50.0, 3), (63.0, 70.0, 7)]
        self.w._apply_turns(turns)
        first = self.w.segments[0]
        self.assertEqual((first["speaker"], first.get("also")), (0, [1]))
        self.assertIsNone(self.w.segments[1].get("also"))
        self.assertIn("Hablante 2", self.w.table.item(0, 1).toolTip())
        self.assertTrue(self.w.table.item(0, 1).data(Qt.UserRole + 2) == [1])
        self.w.dirty = False

    def test_progress_card_shows_while_transcribing_and_hides_after(self):
        if not paths.model_installed("small"):
            self.skipTest("modelo small no instalado")
        self.w.model_box.setCurrentIndex(self.w.model_box.findData("small"))
        self.w.start_transcription()
        APP.processEvents()
        self.assertTrue(self.w.card.isVisible(), "la tarjeta debe verse nada más empezar")
        self.assertEqual(self.w.card.title.text(), "Transcribiendo")
        self.assertTrue(self.w.card.cancel_btn.isVisible())
        wait_for(self.w.worker)
        APP.processEvents()
        self.assertFalse(self.w.card.isVisible())

    def test_progress_card_is_centered_over_the_list(self):
        self.w.card.begin("Transcribiendo", cancel=lambda: None)
        APP.processEvents()
        c, s = self.w.card.geometry().center(), self.w.stack.rect().center()
        self.assertLessEqual(abs(c.x() - s.x()), 3)
        self.assertLessEqual(abs(c.y() - s.y()), 3)
        self.w.card.finish()

    def test_sensitive_option_reaches_worker_and_pauses_label(self):
        if not paths.model_installed("small"):
            self.skipTest("modelo small no instalado")
        self.assertFalse(self.w.chk_sensitive.isChecked())
        self.w.chk_sensitive.setChecked(True)
        self.w.start_transcription()
        self.assertTrue(self.w.worker.sensitive)
        wait_for(self.w.worker)
        APP.processEvents()
        self.assertIn("Pausas", self.w.silence_box.itemText(1))

    def test_language_and_translate_options_default_and_remembered(self):
        from lector_audios.ui import MainWindow
        self.assertEqual(self.w.lang_box.currentData(), "es")
        self.assertFalse(self.w.chk_translate.isChecked())
        w2 = MainWindow({"welcome_done": True, "language": "en", "translate": True})
        self.assertEqual(w2.lang_box.currentData(), "en")
        self.assertTrue(w2.chk_translate.isChecked())
        w2.dirty = False
        w2.close()

    def test_export_dialog_writes_srt_and_adds_missing_extension(self):
        self.fill()
        stem = str(self.dir / "subs")
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (stem, "Subtítulos SubRip (*.srt)"))
        pick_export(".srt")
        self.assertTrue(self.w.export_transcript())
        self.assertTrue((self.dir / "subs.srt").read_text(encoding="utf-8").startswith("1\n00:00:40,000 --> 00:00:46,000"))
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (stem + "_b", "Subtítulos WebVTT (*.vtt)"))
        pick_export(".vtt")
        self.assertTrue(self.w.export_transcript())
        self.assertTrue((self.dir / "subs_b.vtt").read_text(encoding="utf-8").startswith("WEBVTT"))

    def test_auto_detect_is_off_by_default_and_remembered(self):
        from lector_audios.ui import MainWindow
        self.assertFalse(self.w.chk_auto_detect.isChecked())
        w2 = MainWindow({"welcome_done": True, "auto_detect": True})
        self.assertTrue(w2.chk_auto_detect.isChecked())
        w2.dirty = False
        w2.close()

    def test_main_seek_bar_jumps_where_you_click(self):
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest
        self.w.slider.setRange(0, 60000)
        s = self.w.slider
        QTest.mouseClick(s, Qt.LeftButton, Qt.NoModifier, QPoint(int(s.width() * 0.75), s.height() // 2))
        self.assertAlmostEqual(s.value() / 60000, 0.75, delta=0.05)
        QTest.mouseClick(s, Qt.LeftButton, Qt.NoModifier, QPoint(int(s.width() * 0.1), s.height() // 2))
        self.assertAlmostEqual(s.value() / 60000, 0.1, delta=0.05)
        self.assertFalse(self.w._slider_drag)                  # soltar deja la barra libre otra vez

    def test_welcome_dialog_has_four_steps(self):
        from lector_audios.onboarding import STEPS, WelcomeDialog
        d = WelcomeDialog(self.w)
        self.assertEqual(len(STEPS), 4)
        d.go(1)
        d.go(1)
        d.go(1)
        self.assertEqual(d.btn_next.text(), "Empezar")


if __name__ == "__main__":
    unittest.main(verbosity=2)
