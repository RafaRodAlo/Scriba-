# Scriba — Guía de usuario

*Scriba es el nuevo nombre de «Sonora» (y antes «Lector de audios»). Si ya la usabas, tus copias y ajustes siguen ahí.*

Convierte un audio (mp3, wav, m4a, flac, ogg…) en texto **sin internet y sin enviar tu audio a ningún sitio**.
Mientras lo escuchas, ves el texto y marcas quién habla en cada frase.

## 1. Empezar
1. Descomprime la carpeta **Scriba** donde quieras (por ejemplo, en Documentos).
2. Haz doble clic en **Scriba.exe** (el icono de la S azul hecha de barras de sonido). No hace falta instalar nada más.
   - Si Windows avisa («Windows protegió su PC»): pulsa *Más información → Ejecutar de todos modos*.
3. No muevas el .exe fuera de su carpeta: la subcarpeta `models` (el modelo de voz) debe estar a su lado.
4. La primera vez verás una **bienvenida de 4 pasos** con un resumen de cómo se usa. Puedes volver a verla cuando quieras con el botón **Cómo se usa** (abajo a la izquierda).
5. Abajo a la izquierda también eliges el aspecto: **sistema, claro u oscuro**.

## 2. Transcribir un audio
1. Pulsa **Abrir audio** y elige el archivo.
2. Elige el modelo en la lista (el botón **?** de al lado explica para qué sirve cada uno):
   - **small**: rápido y recomendado. **Ya viene incluido**, funciona sin internet.
   - **medium**: más preciso pero más lento. **No viene incluido: hay que descargarlo** (unos 1,5 GB, solo la primera vez, con internet).
     Al elegirlo y pulsar *Transcribir*, la app te avisa y lo descarga sola. **Te dice la carpeta exacta de tu ordenador** donde se guarda:
     normalmente la carpeta `models` que está **al lado de Scriba.exe** y, si esa no se puede escribir (por ejemplo, en
     «Archivos de programa»), una carpeta propia de tu usuario de Windows. La ruta aparece en la ventana del **?**, con botones para
     **abrirla** y **copiarla**. Después funciona sin conexión.
   - Si no tienes internet, puedes copiar dentro de esa carpeta la subcarpeta `models--Systran--faster-whisper-medium` desde otro ordenador que ya lo tenga.
3. Elige el **idioma del audio**: *español* (por defecto), *inglés* o *detectar idioma solo*.
   - Si el audio está en inglés, elige **inglés** (o detectar solo). No lo dejes en español: con algunos modelos acaba
     «traduciendo» al español, pero esa traducción **no es fiable** (en una prueba cambió «plan de contratación» por «plan de invasión»).
   - **Subtítulos en inglés (traducir):** marca esta casilla para que el texto salga **traducido al inglés** aunque el audio esté en
     otro idioma (por ejemplo, un audio en español). Es una función oficial de Whisper y solo traduce **al inglés**; con el modelo
     *medium* acierta más (hay que descargarlo). La app no traduce a otros idiomas.
4. Pulsa **Transcribir**. En el centro de la lista aparece un **recuadro de progreso** con el **porcentaje** en grande, una barra y una
   **cuenta atrás** («Quedan 3:24») que baja sola cada segundo (es una estimación aproximada y aparece cuando ya hay algo avanzado). Mientras carga el modelo la
   barra va y viene sin porcentaje: es normal. Las frases aparecen poco a poco a su alrededor.
   Puedes empezar a escuchar y revisar mientras sigue trabajando. Para pararlo, pulsa **Cancelar** en el recuadro.
   - **Continuar una transcripción a medias:** si la cancelas, cierras la app o se apaga el ordenador a mitad, lo transcrito no se
     pierde. Al volver a abrir ese audio (o recuperarlo en *Recuperar archivos*), el botón dice **Continuar transcripción**: al
     pulsarlo eliges **Continuar desde** la última frase (se conserva lo que ya tienes, con tus correcciones y hablantes) o
     **Empezar de nuevo**.
   - **Captar voces de fondo** (casilla de la barra lateral): apunta también interjecciones como «sí» o «ajá» y voces bajas que
     normalmente se pierden. No siempre las encuentra, puede añadir frases sueltas de más y corta el texto en trozos más cortos.
     En una prueba funcionó con el modelo *small* y no con *medium*.
   - Un audio largo puede tardar; el ordenador puede ir más lento mientras tanto.

## 3. Revisar y marcar las voces
- **Reproducir / Pausa**, **−5 s / +5 s** y la barra para moverte por el audio: **haz clic en cualquier punto de la barra para saltar allí, o arrástrala**
  (se oye mientras la arrastras). La velocidad se puede bajar a 0,5x.
- La frase que suena se **resalta sola** (si «Seguir el audio» está activado).
- Haz clic en una frase para saltar a ese punto del audio.
- Para indicar quién habla, con la frase resaltada pulsa una tecla:

| Tecla | Acción |
|---|---|
| 1 a 9 | Asigna esa voz a la frase (cada una con su color) |
| 0 | Quita la asignación |
| Espacio | Pausa / reproducir |
| ← / → | Retroceder / avanzar 5 s |
| F2, Intro o doble clic | Corregir el texto de la frase: **Intro guarda**, **Esc cancela** |

- Panel **Hablantes** (barra lateral): escribe el nombre junto a cada número (por ejemplo, 1 = Ana, 2 = Luis). Cada voz tiene su color.
- Si marcas una frase con el audio en pausa, la selección salta sola a la siguiente para ir más rápido.

### Detectar hablantes automáticamente
- Pulsa **Detectar** (en el panel Hablantes). Si sabes cuántas personas hablan, elígelo en la lista de al lado («2 personas»,
  «3 personas»…): acierta más. Si no, déjalo en **Auto**.
- La app propone un hablante para cada frase (el primero que habla es el Hablante 1). Funciona en tu ordenador, sin internet.
- **Es una propuesta, no una verdad.** Con voces que se solapan, voces parecidas o audio con ruido puede equivocarse:
  **revísala** y corrige con las teclas 1 a 9. Si ya habías marcado frases a mano, te pregunta antes de reemplazarlas.
- **Voces que se pisan (hablan a la vez):** la detección marca las frases en las que **también habla otra persona**: al lado del nombre sale una marca
  como **«+2»** (pasa el ratón para ver quién), y en los subtítulos el nombre sale como «Ana + Luis: …». **Ojo: marca que se pisan, pero no escribe lo que dice
  la segunda persona**: Whisper transcribe una sola voz a la vez, así que lo que se dice por debajo suele perderse. Para añadirlo, usa el panel
  **Editar** del reproductor («Añadir frase aquí»). El desplegable de *Pausas* **no** tiene que ver con esto: solo muestra tramos sin voz.
  La marca «también habla» se guarda en las copias, pero no aparece en los documentos exportados (.txt/.odt).
- Puedes marcar **«Detectar hablantes al terminar»** (debajo de *Transcribir*): en cuanto acaba la transcripción, la detección
  empieza sola, sin tener que pulsar *Detectar*. Mientras tanto las frases van apareciendo como siempre. Está desactivado por defecto.
- **Si sale un número raro de personas:** la detección automática ya está ajustada para no inventar voces de más (en una prueba, una entrevista de
  3 personas salía con 10 y ahora sale con 3), pero puede juntar dos voces muy parecidas o separar una de más. Si no son las que esperas, **elige
  el número real en la lista y pulsa Detectar otra vez**.
- Tarda un rato en audios largos (en una prueba, unos 11 segundos por cada minuto de audio, en un PC sin tarjeta gráfica).
- Mientras detecta, **la ventana sigue funcionando**: puedes escuchar el audio, corregir frases o desplazarte. Si cierras la app
  mientras tanto, la detección se interrumpe (te avisa antes) y habrá que volver a pulsar *Detectar*.

### Pausas (silencios)
- **Para qué sirve:** muestra cuánto dura cada pausa larga, sin perder la cuenta del tiempo. Es solo para ver; no cambia el texto.
- Los tramos **sin voz** (al principio, entre frases o al final) salen como filas grises: **«Silencio · 40 s»**, con su hora de inicio.
- En el desplegable **«Pausas de … s o más»** (barra lateral) eliges desde cuántos segundos se muestran: 1, 2, 3 (por defecto), 5, 10 o 30,
  o **Pausas: no mostrar**.
- Cuenta como «silencio» todo tramo en el que no se ha reconocido voz (también puede haber música o ruido).
- Las filas de silencio no se exportan ni entran en la búsqueda; solo sirven para ver cuánto dura cada pausa.
- Si un archivo (por ejemplo, la grabación de una videollamada) empieza el audio más tarde que el vídeo, o sus sellos de tiempo van algo más rápidos
  que el audio, la app lo corrige: **los tiempos del texto coinciden con los del reproductor** (en un vídeo de 55 min se midió un adelanto de hasta
  3,4 s al final y ahora queda por debajo de 0,05 s).

### Buscar lo que se ha dicho
- Pulsa **Buscar** (o **Ctrl+F**) y escribe una palabra o una frase. No importan las mayúsculas ni las tildes:
  «cancion» encuentra «Canción».
- Las coincidencias se **resaltan en amarillo** y arriba ves cuántas frases hay («2 de 5 frases»).
- **Intro** o **F3** salta a la siguiente y **Mayús+Intro** o **Mayús+F3** a la anterior. El audio se coloca solo en ese punto,
  así que puedes escuchar cómo se dijo.
- Marca **Solo las que coinciden** para ocultar el resto. **Esc** cierra la búsqueda.
- Busca dentro de una misma frase: si lo que buscas se dijo justo entre dos frases, prueba con una parte.

## 4. Exportar
- Pulsa **Exportar…** (se activa cuando ya hay texto). Primero eliges:
  - el **formato**: **Word (.docx)**, **PDF (.pdf)**, **OpenDocument (.odt)** (LibreOffice, Word…), **Texto (.txt)** o
    subtítulos **.srt** / **.vtt** (ver abajo);
  - los **tiempos**, con tres opciones (debajo ves cómo queda con tus propias frases; los subtítulos siempre llevan tiempos):
    - **Cada intervalo con su hora** (la normal): una línea por frase, cada una con su `[inicio - fin]`.
    - **Intervenciones unidas, con inicio y fin**: las frases seguidas de una misma persona se unen en un bloque.
    - **Sin tiempos**: solo los nombres y el texto, con las intervenciones unidas.
  Después pulsa **Guardar como…**, escribe el nombre y elige la carpeta. La app recuerda el formato y los tiempos para la próxima vez.
- Si sale «No se pudo exportar», lo normal es que ese archivo esté abierto en Word o en un visor de PDF: ciérralo y vuelve a exportar.
  Los mensajes de error salen en español; si viene un «Detalle técnico» en inglés es el texto original del programa que falló, por si hay que mirarlo.
- Después pulsa **Abrir carpeta** (arriba, junto a Exportar): se abre el Explorador de Windows **en la carpeta del archivo**, con él
  señalado. Si aún no has exportado nada, la carpeta del audio.
- **Cada intervalo con su hora** (la opción normal): una línea por frase, con el hablante si lo has marcado. Por ejemplo:
  ```
  [00:00:01 - 00:00:09] Hablante 1: Buenos días, gracias por venir.
  [00:00:09 - 00:00:15] Hablante 1: Hoy revisamos el presupuesto.
  [00:00:16 - 00:00:20] Hablante 2: De acuerdo, ¿y los plazos?
  ```
  Con **Intervenciones unidas**, las dos primeras serían una sola: `[00:00:01 - 00:00:15] Hablante 1: Buenos días… presupuesto.`
  Las frases sin hablante salen **sin nombre**, solo con la hora y el texto: `[00:00:21 - 00:00:30] Seguimos con el orden del día.`
- Tu trabajo se guarda además automáticamente junto al audio en un archivo de texto
  `…recuperable.txt`. Si vuelves a abrir ese audio, **recuperas la revisión** sin volver a transcribir.

### Subtítulos (.srt y .vtt)
- Al exportar, elige **Subtítulos SubRip (.srt)** (el más compatible: VLC, reproductores, editores de vídeo, YouTube) o
  **WebVTT (.vtt)** (para páginas web).
- A diferencia del .txt, **aquí no se unen las frases del mismo hablante**: cada subtítulo conserva su hora.
- Las frases largas se parten en subtítulos cómodos de leer (máximo 2 líneas de 42 letras y unos 7 segundos).
- El nombre del hablante aparece solo cuando cambia de persona («Ana: …»). Las filas de silencio no se exportan.
- Si marcaste **Subtítulos en inglés**, el archivo sale en inglés.

### Reproductor con subtítulos
- Pulsa **Reproductor** (arriba, junto a Buscar): se abre una ventana para **ver u oír el audio o el vídeo con los subtítulos de tu transcripción**
  que aparecen y desaparecen solos en el momento justo, abajo sobre la imagen (en un audio, grandes en el centro).
- Si el hablante está marcado, el subtítulo empieza con su nombre («Ana: …»). Si corriges el texto en la ventana principal, el reproductor se actualiza.
- Controles: **Espacio** pausa o reproduce, **← / →** saltan 5 segundos, **S** muestra u oculta los subtítulos, **Ctrl +** y **Ctrl −**
  (o **A+** / **A−**) cambian el tamaño de la letra, **F** o doble clic = pantalla completa (**Esc** sale). También hay velocidad y volumen.
- **Editar en directo (botón Editar o tecla E):** se abre un panel a la derecha que sigue a la frase que suena. Puedes
  - **cambiar el hablante** (lista del panel, o teclas **1 a 9** y **0** = sin asignar, cuando no estés escribiendo);
  - **corregir el texto** (se pausa solo al empezar a escribir; **Guardar texto** o **Ctrl+Intro**; el punto ● avisa de que hay cambios sin guardar);
  - **ir a la frase anterior o siguiente** con los botones;
  - **añadir una frase** que falte (por ejemplo, una voz de fondo que Whisper no oyó): «Añadir frase aquí» crea una en ese instante, con el hablante que elijas;
  - **eliminar una frase** (siempre pide confirmación; solo se quita de la transcripción).
  Los cambios se reflejan al momento en la lista de la ventana principal y se guardan solos.
- **Pantalla completa:** los controles reaparecen al mover el ratón o pulsar una tecla y se esconden solos pasados unos segundos; el panel de edición se oculta.
- **Abrir…** te deja ver otro archivo: si ya lo transcribiste, sus subtítulos aparecen solos; si no, avisa de que aún no está transcrito.
- El reproductor no usa ningún modelo: solo enseña lo que ya transcribiste. Lo que se pueda abrir depende de los formatos que lea tu Windows.

## 5. Si cierras sin querer o se apaga el ordenador
- Mientras trabajas, la app **guarda sola una copia** cada pocos segundos.
- Si pulsas la X con trabajo sin exportar, la app **te pregunta** antes de cerrar: *Exportar…*, *Cerrar* o *Cancelar*.
  Aunque elijas *Cerrar*, la copia queda guardada.
- Al volver a abrir la app te avisa de lo que quedó sin exportar y abre **Recuperar archivos** (también está en la barra lateral,
  con el número de copias pendientes entre paréntesis).
- En esa ventana puedes **Recuperar en la app** (doble clic), **Exportar…** directamente (a Word, PDF, .odt, .txt o subtítulos),
  **Ver el archivo**
  o **Eliminar copia…** (siempre pregunta antes; solo borra la copia, nunca tu audio ni lo que hayas exportado).
- **Las copias son archivos de texto (.txt) normales**: puedes abrirlos con el Bloc de notas y leer tu transcripción aunque
  no tengas la app. Cada línea es una frase con su hora y su hablante, y la app sabe volver a cargarlas:
  `[00:00:10.00 - 00:00:15.00] (#1) Ana: Perfecto, ¿cuál es el primer paso?`; sin hablante, `[00:00:04.18 - 00:00:09.74] (#-): Bueno, …`.
  Una línea `# completa: no` indica que la transcripción quedó a medias y se puede **continuar**.
- Las copias no se borran solas: están en `%APPDATA%\LectorAudios\recuperacion` (la carpeta conserva el nombre antiguo
  de la app para no perder las copias de quien ya la usaba).

## 6. Problemas habituales
| Problema | Solución |
|---|---|
| La app hace algo raro o da error | Los errores internos se anotan en `%APPDATA%\LectorAudios\errores.log` (escribe esa ruta en el Explorador). Si me lo envías con lo que pulsaste, se puede arreglar |
| No arranca o falta el modelo | Comprueba que la carpeta `models` está junto al .exe. Para «medium» hace falta descargarlo (botón **?**) |
| Tarda mucho | Usa el modelo **small** y cierra otros programas |
| Faltan palabras o hay errores | Normal en audios con ruido o voces solapadas: corrígelo con F2 |
| No suena | Revisa el volumen y el dispositivo de salida de Windows |
| Un audio no se abre | Prueba a convertirlo a mp3 o wav |
