"""Exportacion a .txt, .docx (Word), .odt, .pdf y subtitulos (.srt/.vtt, en subtitles.py).

Tres formas de poner los tiempos (parametro `times`):
  "phrase" (por defecto)  una linea por intervalo, cada una con su hora:
                              [00:00:01 - 00:00:09] Hablante 1: Buenos dias.
                              [00:00:09 - 00:00:15] Hablante 1: Hoy revisamos el presupuesto.
  "block"                 las frases seguidas de una misma persona se unen y llevan solo el inicio y el fin del bloque:
                              [00:00:01 - 00:00:15] Hablante 1: Buenos dias. Hoy revisamos el presupuesto.
  "none"                  igual que "block", sin tiempos:   Hablante 1: Buenos dias. Hoy revisamos...
Sin hablante asignado no se escribe nombre. True equivale a "phrase" y False a "none".
Word, .odt y .pdf se escriben sin librerias extra (el .exe no crece): .docx y .odt son XML comprimido; el PDF lo hace Qt."""
import re
import zipfile
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from . import APP_NAME, subtitles

TIME_COLOR = "55657F"     # gris azulado de la app para la hora

TIMES_PHRASE = "phrase"
TIMES_BLOCK = "block"
TIMES_NONE = "none"
TIMES_MODES = (TIMES_PHRASE, TIMES_BLOCK, TIMES_NONE)


def normalize_times(times) -> str:
    """Admite el modo ("phrase", "block", "none") o un booleano (True: con tiempos por intervalo; False: sin tiempos)."""
    if times in TIMES_MODES:
        return times
    return TIMES_NONE if times is False or times is None else TIMES_PHRASE


def fmt_time(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def _round_time(seconds: float) -> str:
    return fmt_time(int(seconds + 0.5))


def _name(idx, speakers):
    return speakers[idx] if idx is not None and idx < len(speakers) else None


def build_blocks(segments: list[dict], speakers: list[str]) -> list[dict]:
    """Une las frases consecutivas del mismo hablante (aunque haya silencios entre ellas).
    «name» es None si la frase no tiene hablante: entonces no se escribe nombre."""
    blocks: list[dict] = []
    for seg in segments:
        if seg.get("silence"):
            continue
        text = " ".join(seg["text"].split())
        if not text:
            continue
        idx = seg.get("speaker")
        if blocks and blocks[-1]["speaker"] == idx:
            blocks[-1]["end"] = max(blocks[-1]["end"], seg["end"])
            blocks[-1]["text"] += " " + text
        else:
            blocks.append({"speaker": idx, "start": seg["start"], "end": seg["end"], "text": text,
                           "name": _name(idx, speakers)})
    return blocks


def build_phrases(segments: list[dict], speakers: list[str]) -> list[dict]:
    """Una fila por frase (intervalo), sin unir nada. Los silencios y las frases vacias no cuentan."""
    rows = []
    for seg in segments:
        text = " ".join(seg["text"].split())
        if seg.get("silence") or not text:
            continue
        idx = seg.get("speaker")
        rows.append({"speaker": idx, "start": seg["start"], "end": seg["end"], "text": text, "name": _name(idx, speakers)})
    return rows


def build_rows(segments, speakers, times=TIMES_PHRASE) -> list[dict]:
    """Las filas que se escriben: una por intervalo ("phrase") o las intervenciones unidas ("block" y "none")."""
    build = build_phrases if normalize_times(times) == TIMES_PHRASE else build_blocks
    return build(segments, speakers)


def _range(b: dict) -> str:
    a, z = _round_time(b["start"]), _round_time(b["end"])
    return f"[{a}]" if a == z else f"[{a} - {z}]"


def block_line(b: dict, times=TIMES_PHRASE) -> str:
    """Una fila en texto plano: «[hora] Nombre: texto», sin hora o sin nombre segun el caso."""
    parts = [_range(b)] if normalize_times(times) != TIMES_NONE else []
    if b["name"]:
        parts.append(f"{b['name']}:")
    parts.append(b["text"])
    return " ".join(parts)


def build_text(segments, speakers, times=TIMES_PHRASE) -> str:
    mode = normalize_times(times)
    sep = "\n" if mode == TIMES_PHRASE else "\n\n"     # intervalos seguidos, como en una lista; intervenciones, con hueco
    return sep.join(block_line(b, mode) for b in build_rows(segments, speakers, mode)) + "\n"


def export_txt(path: str, segments, speakers, times=TIMES_PHRASE) -> None:
    with open(path, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(build_text(segments, speakers, times))


# Caracteres que el XML no admite (controles raros que a veces cuela un audio): romperian el .docx o el .odt.
_BAD_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


def _x(text: str) -> str:
    return escape(_BAD_XML.sub("", text))


# ---------- .odt (OpenDocument: LibreOffice, Word...) ----------
_NS = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
       'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
       'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
       'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
       'xmlns:dc="http://purl.org/dc/elements/1.1/" '
       'xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0"')


def export_odt(path: str, segments, speakers, title: str = "Transcripción", times=TIMES_PHRASE) -> None:
    mode = normalize_times(times)
    paras = [f'<text:p text:style-name="Titulo">{_x(title)}</text:p>']
    style = "Linea" if mode == TIMES_PHRASE else "Turno"
    for b in build_rows(segments, speakers, mode):
        p = f'<text:p text:style-name="{style}">'
        if mode != TIMES_NONE:
            p += f'<text:span text:style-name="Hora">{_x(_range(b))}</text:span> '
        if b["name"]:
            p += f'<text:span text:style-name="Hablante">{_x(b["name"])}:</text:span> '
        paras.append(p + f'{_x(b["text"])}</text:p>')
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<office:document-content {_NS} office:version="1.2">'
        '<office:automatic-styles>'
        '<style:style style:name="Titulo" style:family="paragraph">'
        '<style:paragraph-properties fo:margin-bottom="0.5cm"/>'
        '<style:text-properties fo:font-size="18pt" fo:font-weight="bold"/></style:style>'
        '<style:style style:name="Turno" style:family="paragraph">'
        '<style:paragraph-properties fo:margin-bottom="0.3cm"/></style:style>'
        '<style:style style:name="Linea" style:family="paragraph">'
        '<style:paragraph-properties fo:margin-bottom="0.15cm"/></style:style>'
        '<style:style style:name="Hora" style:family="text">'
        f'<style:text-properties fo:color="#{TIME_COLOR}"/></style:style>'
        '<style:style style:name="Hablante" style:family="text">'
        '<style:text-properties fo:font-weight="bold"/></style:style>'
        '</office:automatic-styles>'
        f'<office:body><office:text>{"".join(paras)}</office:text></office:body>'
        '</office:document-content>')
    styles = ('<?xml version="1.0" encoding="UTF-8"?>'
              f'<office:document-styles {_NS} office:version="1.2"/>')
    meta = ('<?xml version="1.0" encoding="UTF-8"?>'
            f'<office:document-meta {_NS} office:version="1.2"><office:meta>'
            f'<dc:title>{_x(title)}</dc:title>'
            f'<meta:creation-date>{datetime.now().isoformat(timespec="seconds")}</meta:creation-date>'
            f'<meta:generator>{APP_NAME}</meta:generator></office:meta></office:document-meta>')
    manifest = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" '
        'manifest:version="1.2">'
        '<manifest:file-entry manifest:full-path="/" manifest:version="1.2" '
        'manifest:media-type="application/vnd.oasis.opendocument.text"/>'
        '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
        '<manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>'
        '<manifest:file-entry manifest:full-path="meta.xml" manifest:media-type="text/xml"/>'
        '</manifest:manifest>')
    with zipfile.ZipFile(path, "w") as z:
        # «mimetype» debe ir el primero y sin comprimir (requisito del formato ODF)
        z.writestr(zipfile.ZipInfo("mimetype"), "application/vnd.oasis.opendocument.text",
                   compress_type=zipfile.ZIP_STORED)
        for name, data in (("META-INF/manifest.xml", manifest), ("content.xml", content),
                           ("styles.xml", styles), ("meta.xml", meta)):
            z.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)


# ---------- .docx (Word) ----------
_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_DOCX_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    '<Override PartName="/word/styles.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
    '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
    '<Override PartName="/docProps/app.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
    '</Types>')
_DOCX_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
    'Target="word/document.xml"/>'
    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" '
    'Target="docProps/core.xml"/>'
    '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" '
    'Target="docProps/app.xml"/>'
    '</Relationships>')
_DOCX_DOC_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
    'Target="styles.xml"/></Relationships>')
_DOCX_STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    f'<w:styles {_W}>'
    '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri" '
    'w:eastAsia="Calibri"/><w:sz w:val="22"/><w:szCs w:val="22"/><w:lang w:val="es-ES"/></w:rPr></w:rPrDefault>'
    '<w:pPrDefault><w:pPr><w:spacing w:after="160" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault>'
    '</w:docDefaults>'
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
    '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/>'
    '<w:next w:val="Normal"/><w:qFormat/><w:pPr><w:spacing w:after="240"/></w:pPr>'
    '<w:rPr><w:b/><w:sz w:val="36"/><w:szCs w:val="36"/></w:rPr></w:style>'
    '</w:styles>')


def _run(text: str, props: str = "") -> str:
    rpr = f"<w:rPr>{props}</w:rPr>" if props else ""
    return f'<w:r>{rpr}<w:t xml:space="preserve">{_x(text)}</w:t></w:r>'


def export_docx(path: str, segments, speakers, title: str = "Transcripción", times=TIMES_PHRASE) -> None:
    mode = normalize_times(times)
    # con una linea por intervalo hay muchos parrafos seguidos: el hueco entre ellos es menor
    ppr = '<w:pPr><w:spacing w:after="80"/></w:pPr>' if mode == TIMES_PHRASE else ""
    body = [f'<w:p><w:pPr><w:pStyle w:val="Title"/></w:pPr>{_run(title)}</w:p>']
    for b in build_rows(segments, speakers, mode):
        runs = _run(_range(b) + " ", f'<w:color w:val="{TIME_COLOR}"/>') if mode != TIMES_NONE else ""
        if b["name"]:
            runs += _run(b["name"] + ": ", "<w:b/>")
        body.append(f"<w:p>{ppr}{runs}{_run(b['text'])}</w:p>")
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document {_W}><w:body>{"".join(body)}'
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'   # A4
        '<w:pgMar w:top="1417" w:right="1417" w:bottom="1417" w:left="1417" w:header="708" w:footer="708" w:gutter="0"/>'
        '</w:sectPr></w:body></w:document>')
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    core = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        f'<dc:title>{_x(title)}</dc:title><dc:creator>{APP_NAME}</dc:creator>'
        f'<dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created></cp:coreProperties>')
    app = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
           f'<Application>{APP_NAME}</Application></Properties>')
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, data in (("[Content_Types].xml", _DOCX_TYPES), ("_rels/.rels", _DOCX_RELS),
                           ("word/_rels/document.xml.rels", _DOCX_DOC_RELS), ("word/document.xml", document),
                           ("word/styles.xml", _DOCX_STYLES), ("docProps/core.xml", core), ("docProps/app.xml", app)):
            z.writestr(name, data)


# ---------- .pdf ----------
def build_html(segments, speakers, title: str, times=TIMES_PHRASE) -> str:
    mode = normalize_times(times)
    paras = [f"<h1>{escape(title)}</h1>"]
    for b in build_rows(segments, speakers, mode):
        p = f'<span style="color:#{TIME_COLOR}">{escape(_range(b))}</span> ' if mode != TIMES_NONE else ""
        if b["name"]:
            p += f"<b>{escape(b['name'])}:</b> "
        paras.append(f"<p>{p}{escape(b['text'])}</p>")
    gap = 4 if mode == TIMES_PHRASE else 8
    return ("<html><head><style>h1 { font-size: 18pt; margin-bottom: 12pt; } "
            f"p {{ margin-bottom: {gap}pt; line-height: 130%; }}</style></head><body>" + "".join(paras) + "</body></html>")


def export_pdf(path: str, segments, speakers, title: str = "Transcripción", times=TIMES_PHRASE) -> None:
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QFont, QPageLayout, QPageSize, QPdfWriter, QTextDocument

    with open(path, "ab"):      # si esta abierto en otro programa, avisa aqui (Qt fallaria sin decir nada)
        pass
    writer = QPdfWriter(path)
    writer.setPageSize(QPageSize(QPageSize.A4))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter)   # Qt ya pone 2 cm y el numero de pagina
    writer.setTitle(title)
    writer.setCreator(APP_NAME)
    doc = QTextDocument()
    doc.setDefaultFont(QFont("Segoe UI", 11))
    doc.setHtml(build_html(segments, speakers, title, times))
    doc.print_(writer)
    del writer      # cierra el archivo


# ---------- comun ----------
TEXT_FORMATS = (".txt", ".docx", ".odt", ".pdf")      # admiten elegir los tiempos
SUBTITLE_FORMATS = (".srt", ".vtt")                    # siempre llevan tiempos (cada frase, su hora)


def export_file(path: str, segments, speakers, title: str = "Transcripción", times=TIMES_PHRASE) -> None:
    low = path.lower()
    if low.endswith(".odt"):
        export_odt(path, segments, speakers, title, times)
    elif low.endswith(".docx"):
        export_docx(path, segments, speakers, title, times)
    elif low.endswith(".pdf"):
        export_pdf(path, segments, speakers, title, times)
    elif low.endswith(SUBTITLE_FORMATS):
        build = subtitles.build_srt if low.endswith(".srt") else subtitles.build_vtt
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(build(segments, speakers))
    else:
        export_txt(path, segments, speakers, times)
