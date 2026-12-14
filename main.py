import sys


def selftest(audio: str, out: str) -> None:
    """Comprobacion sin ventana: transcribe un audio y escribe el resultado en un fichero."""
    from faster_whisper import WhisperModel
    from lector_audios.paths import model_root

    try:
        model = WhisperModel("small", device="cpu", compute_type="int8",
                             download_root=str(model_root("small")), local_files_only=True)
        segs, _ = model.transcribe(audio, language="es", vad_filter=True)
        text = "\n".join(s.text.strip() for s in segs)
        open(out, "w", encoding="utf-8").write("OK\n" + text)
    except Exception as exc:  # noqa: BLE001
        open(out, "w", encoding="utf-8").write(f"ERROR: {exc!r}")


def selftest_diar(audio: str, out: str) -> None:
    """Comprobacion sin ventana de la deteccion de hablantes (desde el .exe), por el MISMO camino que la app:
    en un proceso aparte. Mide ademas cuanto se para el bucle de eventos (en la app seria la ventana)."""
    import time

    try:
        from PySide6.QtCore import QCoreApplication, QTimer

        from lector_audios.diarizer import DiarizeWorker

        app = QCoreApplication([])
        gaps, last = [], [time.perf_counter()]

        def tick():
            now = time.perf_counter()
            gaps.append(now - last[0])
            last[0] = now

        timer = QTimer()
        timer.setInterval(50)
        timer.timeout.connect(tick)
        timer.start()
        result = {}
        worker = DiarizeWorker(audio, 0, 0)
        worker.finished_ok.connect(lambda turns: result.update(turns=turns))
        worker.failed.connect(lambda msg: result.update(error=msg))
        worker.finished.connect(app.quit)
        QTimer.singleShot(300000, app.quit)
        t0 = time.perf_counter()
        worker.start()
        app.exec()
        if "turns" not in result:
            raise RuntimeError(result.get("error", "la deteccion no termino"))
        turns = result["turns"]
        n_voces = len({t[2] for t in turns})
        open(out, "w", encoding="utf-8").write(
            f"OK {n_voces} voces, {len(turns)} turnos, {time.perf_counter() - t0:.1f} s, "
            f"ventana parada como maximo {max(gaps):.2f} s")
    except Exception as exc:  # noqa: BLE001
        open(out, "w", encoding="utf-8").write(f"ERROR: {exc!r}")


def selftest_player(media: str, out: str) -> None:
    """Comprobacion sin ventana del reproductor con subtitulos (desde el .exe)."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6.QtCore import QEventLoop, QTimer
        from PySide6.QtWidgets import QApplication

        from lector_audios.player_ui import PlayerWindow

        app = QApplication([])

        def pump(ms):
            loop = QEventLoop()
            QTimer.singleShot(ms, loop.quit)
            loop.exec()

        w = PlayerWindow()
        segs = [{"start": 0.5, "end": 2.5, "text": "Subtitulo de prueba", "speaker": None}]
        w.open_media(media, segs, [f"Hablante {i}" for i in range(1, 10)])
        pump(2500)
        w.player.setPosition(1000)
        pump(600)
        open(out, "w", encoding="utf-8").write(
            f"OK video={w.view.has_video} duracion={w.player.duration()} subtitulo={w.view.shown_text()!r}")
        del app
    except Exception as exc:  # noqa: BLE001
        open(out, "w", encoding="utf-8").write(f"ERROR: {exc!r}")


def selftest_i18n(out: str) -> None:
    """Comprobacion sin ventana de que los botones estandar de Qt salen en español (desde el .exe)."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox

        from lector_audios import i18n

        app = QApplication([])
        loaded = i18n.install(app)
        box = QMessageBox(QMessageBox.Question, "t", "x", QMessageBox.Yes | QMessageBox.No)
        texts = [b.text().replace("&", "") for b in box.buttons()]
        ok = QMessageBox(QMessageBox.Information, "t", "x", QMessageBox.Ok | QMessageBox.Cancel)
        texts += [b.text().replace("&", "") for b in ok.buttons()]
        open(out, "w", encoding="utf-8").write(f"{'OK' if texts == ['Sí', 'No', 'Aceptar', 'Cancelar'] else 'MAL'} "
                                               f"{loaded} {texts}")
        del app
    except Exception as exc:  # noqa: BLE001
        open(out, "w", encoding="utf-8").write(f"ERROR: {exc!r}")


def selftest_export(folder: str, out: str) -> None:
    """Comprobacion sin ventana de la exportacion (Word, PDF, .odt, .txt) desde el .exe: escribe los 4 en «folder»."""
    import os

    try:
        from PySide6.QtWidgets import QApplication

        from lector_audios.exporter import export_file

        app = QApplication([])
        segs = [{"start": 4.18, "end": 9.74, "text": "Frase de prueba sin hablante.", "speaker": None},
                {"start": 10.0, "end": 15.0, "text": "Frase de prueba con hablante.", "speaker": 0}]
        sizes = []
        for ext in (".docx", ".pdf", ".odt", ".txt"):
            path = os.path.join(folder, "prueba" + ext)
            export_file(path, segs, ["Ana"], "Prueba de exportación", times=ext != ".txt")
            sizes.append(f"{ext}={os.path.getsize(path)}")
        open(out, "w", encoding="utf-8").write("OK " + " ".join(sizes))
        del app
    except Exception as exc:  # noqa: BLE001
        open(out, "w", encoding="utf-8").write(f"ERROR: {exc!r}")


def main():
    if len(sys.argv) == 7 and sys.argv[1] == "--diarize-child":
        # Proceso interno de la deteccion de hablantes (lo lanza la propia app): sin ventana ni Qt.
        from lector_audios.diar_child import run
        sys.exit(run(*sys.argv[2:]))
    if len(sys.argv) == 4 and sys.argv[1] == "--selftest":
        selftest(sys.argv[2], sys.argv[3])
        return
    if len(sys.argv) == 4 and sys.argv[1] == "--selftest-player":
        selftest_player(sys.argv[2], sys.argv[3])
        return
    if len(sys.argv) == 3 and sys.argv[1] == "--selftest-i18n":
        selftest_i18n(sys.argv[2])
        return
    if len(sys.argv) == 4 and sys.argv[1] == "--selftest-export":
        selftest_export(sys.argv[2], sys.argv[3])
        return
    if len(sys.argv) == 4 and sys.argv[1] == "--selftest-diar":
        selftest_diar(sys.argv[2], sys.argv[3])
        return
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from lector_audios import errorlog, i18n, settings, theme
    from lector_audios.ui import MainWindow

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    i18n.install(app)                     # botones y menus de Qt en español (antes de crear ventanas)
    app.setWindowIcon(theme.app_icon())   # tambien en el reproductor y los dialogos
    prefs = settings.load()
    theme.apply(app, prefs.get("theme", "system"))
    win = MainWindow(prefs)
    errorlog.install(win.say)          # un error inesperado queda anotado en errores.log
    win.show()
    QTimer.singleShot(250, win.startup)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
