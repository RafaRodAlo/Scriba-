"""Abrir el Explorador de Windows con un archivo señalado."""
import os
import subprocess
from pathlib import Path


def explorer_select_command(path) -> str:
    """Orden para abrir la carpeta del archivo con el archivo señalado.

    Va como TEXTO y no como lista: con una lista, Python entrecomilla «/select,ruta» entero cuando la ruta
    tiene espacios ("/select,C:\\Mis audios\\x.wav") y Explorer, al no entenderlo, abre Documentos."""
    return f'explorer /select,"{os.path.normpath(str(path))}"'


def reveal(path) -> bool:
    """Abre la carpeta del archivo con él señalado; si el archivo ya no está, abre su carpeta. False si tampoco existe."""
    p = Path(path)
    if p.exists():
        subprocess.Popen(explorer_select_command(p))
        return True
    if p.parent.exists():
        os.startfile(str(p.parent))
        return True
    return False
