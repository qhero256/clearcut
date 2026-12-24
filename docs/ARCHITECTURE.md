# Arquitectura y detalle

Se lee cuando [REGLAS.md](REGLAS.md) y [MAP.md](MAP.md) no bastan. Rehecho en la v5.0; lo que valía de la v4 se conserva.

## Decisiones de diseño

| Decisión | Por qué |
|---|---|
| **Qt 6 (PySide6-Essentials) + PyAV** | La interfaz de CustomTkinter no daba para un editor: sin vista previa en tiempo real ni línea de tiempo fluida. Qt pinta con aceleración, funciona igual en los tres sistemas y PyAV lee cualquier video sin abrir procesos. Solo «Essentials»: sin QtMultimedia ni WebEngine, unos 200 MB menos. |
| **Composición con QPainter en memoria**, no con filtros de ffmpeg | La vista previa y la exportación salen de la misma función. Con grafos de ffmpeg habría dos motores que nunca coinciden del todo. |
| **Color en una tabla 3D (LUT)** | Brillo, contraste, filtros y temperatura se juntan en una sola tabla de 25³ y se aplican de una pasada, sin importar cuántos ajustes haya. |
| **Trabajos largos en otro proceso** | Python no puede cancelar un hilo ni un ffmpeg hijo sin restos. Un proceso sí: se mata su grupo y se borra su carpeta. |
| **Entorno de Python propio en la carpeta del usuario** | El `.venv` dentro del programa dejó de abrir cuando Linux cambió de controlador NTFS. |
| **Sin torch** | Varios GB y no arranca en procesadores viejos. La voz usa el programa oficial de DeepFilterNet (36 MB); lo demás, numpy y onnxruntime. |

## El proyecto (`studio/model.py`)

- `Project.tracks[0]` es la pista de más arriba (tapa a las demás); la principal es la de video de más abajo y las de
  sonido van al final. Los tiempos van en segundos, ajustados al fotograma.
- `Clip.x/y` son anchos/altos del lienzo desde el centro; `size` es el alto de letra respecto al lienzo. Así un proyecto se
  ve igual en 480p que en 4K y al cambiar de horizontal a vertical.
- `Clip.keys = {propiedad: [[t, valor, suavizado], …]}`: fotogramas clave de `x, y, scale, rotation, opacity, volume`.
- `Clip.sound` cambia solo el sonido (la voz limpia) y `Clip.mask` solo el recorte (fondo quitado): el original no se toca
  y siempre se puede volver.
- La pista principal no deja huecos al borrar o recortar, y lo que está encima (textos, música) sigue a su clip
  (`anchors()` / `follow()`).
- Archivo `.clearcut`: JSON. Puede venir de otra persona, así que `from_dict` solo acepta campos conocidos, de su tipo y
  dentro de `LIMITS`; máximo 50 MB y 5.000 clips.
- `studio/doc.py` es el único que cambia el proyecto: cada acción termina en un `commit()` que guarda el paso para deshacer
  y avisa a los paneles. Autoguardado a los 15 s en la carpeta de datos; tras un cierre brusco se ofrece recuperarlo.

## Vista previa y exportación

```
player.py  hilo de sonido: Mixer → tarjeta   (es el reloj)
           hilo de imagen: Compositor.render(t) → stage.py
render.py  Compositor.render(t) → YUV → códec      Mixer → AAC/MP3/WAV
```

- Si el equipo no llega, la vista previa **baja la resolución**, nunca la sincronía (`Player.max_level` según el nivel de
  rendimiento). La exportación siempre es a resolución completa.
- `media.FramePool` tiene pocos videos abiertos (cada uno gasta memoria) y decodifica ya escalado.
- `render.plain_clip()`: si en ese instante no hay nada que componer, el fotograma va directo sin pasar por RGB (18 fps en
  vez de 8 en el equipo del autor, a 1080p).
- `render.measure()` + `_Loud`: el volumen final se iguala en dos pasadas, como en la cadena de voz.
- El video exportado lleva marcas de color BT.709 y se escribe con otro nombre hasta terminar.
- Si hay codificador de la tarjeta gráfica (`gpu_codec`), se prueba de verdad antes de ofrecerlo.

## Trabajos largos (`studio/jobs.py` + `studio/worker.py`)

`Jobs.run(tarea, datos, título, done, failed, out, inputs)` escribe un `encargo.json` y lanza
`main.py --trabajo encargo.json`. Uno a la vez. El proceso escribe una línea JSON por aviso (`{"m":…, "p":0-1}`) y al final
`{"done":…}` o `{"error":…}`. Los resultados nacen en una carpeta oculta junto al destino y se mueven al terminar; si se
cancela o falla, se borra la carpeta y no queda nada a medias.

## Módulos potentes (`modules/power/`) — opcionales

| Para qué | Modelo | Tamaños |
|---|---|---|
| Subtítulos | Whisper (faster-whisper) | tiny · base · small · large-v3-turbo |
| Quitar el fondo | MediaPipe Selfie · MODNet · BiRefNet lite | rápida · buena · la mejor |
| Separar voz y música | HT-Demucs ft (voz) | una |
| Mejorar resolución | Real-ESRGAN x4v3 | una |

- Un **paquete** (librerías con versión y suma, `requirements/*.txt`) va a `packs/<nombre>-<suma>` y un **modelo** (tamaño y
  SHA-256 fijados) a `models/<clave>-<versión>`. Borrarlos no afecta a la app.
- Tarjeta gráfica: NVIDIA (CUDA 12, controlador ≥ 525 y ≥ 3,5 GB) y DirectX 12 en Windows. Si falla, sigue con el procesador.
- **DirectML da resultados incorrectos con Demucs**: separar pistas lo tiene desactivado. `onnxruntime-gpu` está fijado en
  1.26.0, la última que sirve para tarjetas de hace unos años.
- `core/performance.py` elige el nivel (Ligero / Equilibrado / Potente). Nunca propone «Potente» solo.

## Editar con una IA de fuera (`modules/llm.py`, `studio/plan.py`, `studio/assistant.py`)

- **`llm.SERVICES`**: el catálogo. Casi todos hablan como ChatGPT (`/models` y `/chat/completions`); Claude tiene lo suyo y Perplexity va por
  `/orchestrator/v1`. Se manda solo el modelo y los mensajes: cada servicio rechaza ajustes distintos. Uno nuevo es una línea.
- **`plan.py` es la frontera.** `request` describe el proyecto con texto; `read` convierte la respuesta en cambios de una lista cerrada y
  descarta lo que no encaja; `describe` los cuenta en palabras; `apply` los hace con un solo deshacer.
- La IA da los tiempos sobre la línea **como estaba**; `apply` corta de atrás adelante y corrige lo demás.
- La IA no oye: para lo que depende del sonido (silencios, voz, subtítulos) solo puede pedir que se abra el ayudante.
- **Sin clave** (`by_hand`): la misma petición se copia y se pega en la página de cualquier IA.

## Primer arranque

`ClearCut.sh/.command/.bat` → si no hay entorno, bajan **uv** (suma fijada) y con él un Python propio en la carpeta de
datos → `core/setup.py` instala los paquetes con `--require-hashes` y enseña el avance → crea el acceso directo → abre la
app. Sin permisos de administrador. `CLEARCUT_DATA` cambia la carpeta de datos (la usan las pruebas).

En Linux, `core/screen.py` mira si falta `libxcb-cursor` (falta en casi todas las distribuciones) y carga la que trae la app.

---

## Voz: `modules/clearcut/`

| Modo | Valor | Qué hace |
|---|---|---|
| **Completo** | `full` | Voz con IA + respiros + ecualizador + volumen + puerta + corte de silencios |
| **Solo audio** | `audio_only` | Lo mismo sin cortar (la duración no cambia) |
| **Solo cortes** | `cuts_only` | Corta sobre el original; el sonido no se toca |

```
entrada ▼ ffmpeg → WAV float32 a 48 kHz mono
        ▼ denoise.py: programa deep-filter (límite df_atten_lim, para no comerse inicios de palabra)
        ▼ respiros: se DETECTAN aquí
        ▼ pasada 1: filtros + loudnorm en modo medir
        ▼ pasada 2: highpass · ecualizador ×3 · deesser · compand · loudnorm lineal · agate
        ▼ respiros: se APLICAN aquí
        ▼ cutter.py (solo en «completo») → archivo final
```

Un filtro con el campo vacío o en 0 no se pone. La puerta se pide en dB y el motor la pasa a lineal.

### Quita-respiraciones (`modules/clearcut/breath.py`) — 100% offline, sin IA pesada
Opcional (`remove_breaths`, `breath_atten_db`). Detecta respiros/resollos entre frases y los
**baja** (no los borra) para que la voz suene natural — como iZotope RX / Adobe Podcast con los
respiros. Análisis de señal con **numpy puro** (no librosa, no IA): corre rápido incluso en
equipos modestos. Procesa por bloques (`_CHUNK_FRAMES`) para no reventar la RAM en audios largos.
- **Discriminación respiro vs voz vs consonante**: voz = tonal (autocorrelación alta vía
  Wiener–Khinchin en la banda 70–400 Hz) → se preserva; respiro = ruido soplado sin tono +
  energía media (ni silencio ni voz) + centro espectral < 2400 Hz + duración 70–600 ms → se atenúa;
  fricativa "s"/"f" = corta y aguda → los filtros de duración/centroide la dejan pasar.
- **Chequeo de hueco** (`_GAP_WIN`, `_NEIGH_DB`): un candidato se DESCARTA si está flanqueado por
  voz fuerte (> `loud - 8 dB`, `loud` = percentil 80) a AMBOS lados en ±120 ms — un respiro real
  siempre tiene una pausa a al menos un lado. Esto blinda contra pisar palabras: verificado en
  audio real del usuario, 0 de 24 detecciones eran voz (antes del chequeo, 1 de 60).
- **Guarda de COLA DE PALABRA** (`_TAIL_WIN`, `_TAIL_VOICING`, `_TAIL_DB`): se descarta el
  candidato si justo ANTES (35 ms, sin pausa) hay voz tonal fuerte → es el final de una palabra
  apagándose, no un respiro (un respiro real viene después de una pausa). Sin esto el volumen
  "se caía" al terminar de hablar. Medido en audio real del usuario: 4/16 → **0/11**.
- **NO corta nada**: `attenuate_file` solo multiplica por una envolvente de ganancia
  (`out = y * gain`), misma longitud exacta — es imposible que elimine muestras. Verificado.
- **Orden crítico (desacople detección/aplicación)**: se DETECTA sobre `audio_clean` (post-IA,
  pre-master, donde el respiro se distingue claramente de la voz) pero la atenuación se APLICA
  sobre `audio_mastered` (post EQ/compand/loudnorm/gate). Motivo: el `compand` expande los niveles
  bajos y, si se atenuara antes, RE-INFLARÍA el respiro hasta el nivel de la voz. `detect_file()`
  devuelve las regiones; `attenuate_file(..., regions=...)` las aplica. Master conserva longitud/sr,
  así que las muestras alinean. Verificado: respiro más fuerte pasa de −16 dB (nivel de voz, ya
  comprimido) a −36 dB (20 dB bajo la voz).
- Se ejecuta solo en modos `full`/`audio_only` (en `cuts_only` el audio no se toca); igual en `preview()`.
- Deps: numpy + soundfile (ya presentes en ClearCut). ON por defecto, 20 dB, desde v4.20.

### Parámetros ClearCutConfig (defaults = preset "Voz natural")

| Parámetro | Default | Legacy v3.40 | Notas |
|---|---|---|---|
| `mode` | `"full"` | — | full / audio_only / cuts_only |
| `highpass_freq` | `"115"` | `"115"` | Hz; vacío/0 = off |
| `df_atten_lim` | `"45"` | `"100"` | dB máx. de reducción IA; 100 = sin límite (corta onsets) |
| `remove_breaths` | `True` | — | quita-respiraciones (breath.py); **ON por defecto** (v4.20+) |
| `breath_atten_db` | `"18"` | — | dB que se bajan los respiros (12–24 típico) |
| `save_audio_copy` | `False` | — | guarda además el audio en WAV 24-bit sincronizado (`<salida>_audio.wav`); solo entradas de video |
| `eq_box_freq/gain/width` | `350 / -6 / 1.5` | `350 / -12 / 1.5` | -12 dejaba la voz fina |
| `eq_mud_freq/gain/width` | `250 / -3 / 1.0` | `250 / -4 / 1.0` | |
| `eq_air_freq/gain` | `12000 / 3` | `12000 / 6` | +6 siseaba |
| `enable_subboost` | `False` | `True` | OFF por defecto (v4.20+): micros de voz cercanos ya tienen graves de sobra |
| `deesser_intensity` | `"0.3"` | `"0.4"` | 0 = off |
| `compand_points` | `"-80/-80 -50/-42 -30/-24 0/-6"` | `"-90/-90 -40/-25 -20/-9 0/-3"` | la curva legacy subía +15 dB las respiraciones |
| `compand attacks/decays` | `0.003 / 0.15` | hardcoded | NUNCA attacks=0 (clicks) |
| `loudness_i` | `"-16"` | `"-16"` | LUFS; 2 pasadas linear; vacío = off |
| `loudness_tp` | `"-1.5"` | `"-1.5"` | dBTP |
| `gate_threshold` | `"-48"` | `"-35"` | dB → lineal en engine; **-35 corta inicios de palabra**; vacío = off |
| `gate_release` | `"250"` | `"100"` | ms |
| `gate ratio/attack` | `2 / 5` | hardcoded | ratio 2 = expansión suave (5-10 mutea onsets) |
| `cut_margin` | `"0.4s"` | `"0.3s"` | margen que se deja a cada lado de la voz |
| `cut_threshold` | `"4"` | — | % del máximo; el cortador lo limita según el ruido y la voz del propio audio (regla 23) |
| `video_codec/crf/fps/preset` | `libx264 / 20 / 30 / fast` | igual | |
| `audio_bitrate/sample_rate` | `320k / 48000` | igual | |

## Cadena de audio — principios de calidad

- **No doblar cuantización**: float32 en toda la cadena; 16-bit/aac solo al final.
- **Compresor**: `attacks` NUNCA 0 (clicks); usar 0.003.
- **Gate**: umbral -48 dB y ratio 2. Un gate a -35 dB con ratio 5+ mutea los inicios suaves
  de palabra tras un silencio (quedan a -38…-45 dB tras normalizar a -16 LUFS).
- **Loudnorm**: SIEMPRE 2 pasadas con `linear=true` — el modo dinámico bombea. Si la medición
  falla (JSON no parseable, valores inf) se degrada a 1 pasada.
- **DeepFilterNet**: el programa trabaja a 48 kHz; `atten_lim_db≈45` conserva los inicios de palabra. Etiquetar el
  resultado con otra frecuencia cambia el tono.

## Corte de silencios (modules/clearcut/cutter.py)

Desde la v4.45 el corte es nuestro. Antes lo hacía auto-editor entero y su
renderizador falló dos veces **en silencio, sin devolver error** (ver
`docs/BUGS.md`): la segunda dejó negro el 58 % de un video de 15 min.

**Detectar** — RMS en ventanas de 20 ms sobre el audio a 8 kHz mono. El umbral
se ata al archivo:

```
ruido  = percentil 10 de los dB      voz = percentil 95
umbral = clamp(lo que pide el usuario, ruido + 6 dB, voz − 25 dB)
```

Un umbral fijo no vale: un audio ya limpiado tiene el suelo en −70 dB y uno
recién grabado en −45. El 4 % de auto-editor (= −28 dBFS fijo) se comía la voz
suave del primero.

Después se cierran las pausas de menos de `min_silence` (0,35 s por defecto):
cortar una coma suena atropellado. A cada trozo de voz se le añade el margen a
los dos lados y se fusionan los que se solapen.

**Cortar** — un solo pase de ffmpeg:

```
[0:v]select='…',setpts='(T + lo ya conservado − inicio del trozo)/TB',fps=R[v]
[0:a]asetnsamples=64,aselect='…',asetpts=N/SR/TB[a]
```

El grafo va en un ARCHIVO (`_script_flag()`: ffmpeg 7 cambió la opción y el 9 quitó
la vieja): con 200 trozos pasa de 6 KB y hay sistemas que no aceptan argumentos
tan largos. Las condiciones van por mitades (`_by_segment`): con mil trozos son
diez comparaciones por fotograma.

Cuatro detalles que no son opcionales:

- **Bordes a la rejilla del sonido** (64 muestras, 1,33 ms) y cada fotograma con su
  instante real: así imagen y sonido duran lo mismo trozo a trozo y el error no se
  suma. Repartir los fotogramas «por número» desfasaba 1,56 s en 205 cortes.
- **`output_fps()`**: el ritmo del original si es fijo; si es variable, el habitual
  (24, 25, 30, 50, 60) que no pierde ninguno en promedio.
- **`_color_args()`** copia `color_range`, `color_space`, `color_transfer` y
  `color_primaries`. Sin ellas el archivo sale «sin marcar», cada reproductor
  adivina, y el resultado se ve más oscuro o lavado.
- **Comprobación final**: si la duración real se desvía más de un 2 % de la
  esperada, error. Lo que hundió a auto-editor fue fallar sin avisar.

Medido sobre la grabación real del usuario (890 s):

| | auto-editor | cutter.py |
|---|---|---|
| Fotogramas negros | 58 % | **0 %** |
| Brillo medio / máximo | 17,2 / 56,4 | **59,9 / 210,7** (entrada: 52,5 / 210,7) |
| Voz conservada | 331 s | **488 s** |
| Desfase A/V | — | **0,15 s** |
| Tiempo de proceso | ~11 min | ~11 min |

## Música: `modules/pythocut/` y `modules/loopy/`

- `remix.py` calcula por cada pulso su timbre (26 bandas mel) y sus notas (12), y busca dos pulsos que suenen igual **con lo
  que los rodea**. Salta de uno a otro con un fundido corto. El principio y el final son siempre los originales.
- Los saltos son de **compases enteros** (`_bar` estima cuántos pulsos tiene el compás): si no, se nota.
- La duración exacta se clava cambiando la velocidad un 3 % como mucho, sin tocar el tono.
- `loopy`: el video va y vuelve; el tramo se codifica una vez y se repite copiando. La vuelta se decodifica por trozos
  porque `reverse` de ffmpeg guarda todos los fotogramas en memoria (un minuto en Full HD son 5 GB).

## Fotos: `modules/piccut/`

### Modos (`resize_mode`)
| Modo | Valor | Descripción |
|---|---|---|
| **Escalar + recortar** | `scale_crop` | Escala proporcional hasta cubrir + recorte central en un solo LANCZOS (`ImageOps.fit`) |
| **Solo lienzo** | `canvas` | La imagen NO se escala (Paint.NET "Tamaño del lienzo", ancla centro): recorta el centro si es mayor; si es menor la centra sobre `canvas_bg` (transparente si tiene alpha) |

### ✨ Mejora mágica (`magic=True`)
- Al ampliar (scale > 1 en scale_crop): **escalado por pasos ≤2× con LANCZOS + UnsharpMask
  suave entre pasos** (`_stepped_upscale`) — evita el desenfoque "lavado" de un resize único.
- Siempre: `_magic_enhance` = autocontrast(cutoff=1, preserve_tone) + Color 1.06 +
  Contrast 1.03 + UnsharpMask(1.4/70/3). El canal alpha se separa y se restaura (los
  enhance de PIL no soportan RGBA directo).
- No es IA generativa: es remuestreo + realce de alta calidad con Pillow.

### Comportamiento común
- Recorre la carpeta (y subcarpetas si `recursive=True`), extensiones: png/jpg/jpeg/webp/bmp/tif/tiff.
- **Nunca re-procesa la carpeta de salida** aunque esté dentro de la de entrada
  (comparación con `normcase` + separador — sin falsos positivos por prefijo).
- Corrige orientación **EXIF**; RGBA/P/LA → RGB al guardar como JPG.
- En modo canvas el paste va **SIN máscara**: con máscara PIL mezcla el alpha con el fondo
  y lo altera (bug encontrado en test: alpha 120 → ~56).
- Colisiones de nombre entre subcarpetas → sufijos `_1`, `_2`… (solo dentro del lote;
  re-ejecutar sobrescribe resultados anteriores, no duplica).
- Los originales no se tocan; salida default: `<entrada>/PicCut_<W>x<H>/`.
- **preview(cfg, progress)**: procesa la primera imagen a un temporal y la página la enseña.

### PicCutConfig
| Parámetro | Default |
|---|---|
| `resize_mode` | `"scale_crop"` |
| `width` / `height` | `"1280"` / `"720"` |
| `magic` | `False` |
| `canvas_bg` | `"#000000"` (hex; PNG con alpha → fondo transparente) |
| `quality` | `"95"` (JPG/WebP) |
| `recursive` | `True` |

## Pistas: `modules/mixcut/`

| Modo | Valor | Qué hace |
|---|---|---|
| **Separar pistas** | `split` | Escribe DOS archivos: el video sin audio y el audio aparte (formato elegible: WAV 24/16-bit, MP3, AAC) |
| **Quitar audio** | `mute` | Video sin pista de audio |
| **Reemplazar audio** | `replace` | Pone el audio nuevo y descarta el que hubiera (`-map 0:v:0 -map 1:a:0`) |

### Detalles
- **Sincronía**: el desfase se aplica con `-itsoffset` ANTES del `-i` del audio (reescribe sus
  timestamps). Es la forma correcta: no recorta ni rellena. `match_shortest` añade `-shortest`
  para que no quede video sin sonido (o al revés) si las duraciones no coinciden.
- Si la calidad es "original" el video se copia (`-c:v copy`): 1-7 s incluso en videos largos.
- `has_audio()` detecta si el video trae pista de audio (la ventana avisa).
- Verificado: split → video 45,2 s + audio 45,0 s; replace → 45,0 s con ambas pistas; 720p → 1280×720.

---

## Preferencias (`core/settings.py`)

`get(clave, defecto)` y `set(clave, valor)` sobre un JSON en la carpeta de configuración del sistema
(`~/.config/ClearCut`, `%APPDATA%\ClearCut`, `~/Library/Application Support/ClearCut`). Se escribe a un temporal y se
renombra: un apagón no lo deja a medias.

## Idiomas

Catorce, un archivo por idioma: `core/lang/<código>.json`, `{texto español: traducción}`. Solo se carga el elegido
(`core/i18n.py`; la primera vez, el del sistema). `t("…")` traduce textos fijos y `tp(aviso)` los avisos de los motores,
que llevan datos dentro (claves con `{}`). Si falta una traducción sale el español. `tools/i18n_check.py` recorre el código y
las tablas (`tables()`) y falla si falta o sobra alguna, o si un `{hueco}` no coincide, en cualquier idioma.
`CC_LANG=todos python tests/test_languages.py` abre la app en cada uno y busca textos sin traducir o cortados.

- **Añadir un idioma:** su línea en `LANGUAGES` (`i18n.py`) y en `REGION` (`style.py`), y su `.json`. Si usa letras que Inter no trae,
  qué letra del sistema se prefiere va en `style.LETTERS`.
- **De derecha a izquierda** (`i18n.RTL`: árabe y persa): Qt voltea la ventana. Lo que va por tiempo o por números (línea de tiempo,
  visor, reproductor, barras) se marca con `style.ltr()`; lo que se dibuja a mano mira `layoutDirection()`.
- **Títulos** (`compositor._draw_text`): se dibujan palabra a palabra, así que el orden de lectura lo pone `_visual`; el chino y el
  japonés, sin espacios, se parten con `_BREAK`; y si la letra elegida no trae todas las griegas del texto, va entero en Inter.
