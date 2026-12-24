# Reglas duras de ClearCut — no revertir

Cada una arregla un fallo reportado o medido. Si algo del código te parece raro, mira primero [BUGS.md](BUGS.md).

## Motores (`modules/`)

| # | Regla | Si la rompes… |
|---|-------|---------------|
| 1 | `cuts_only` **no** pre-estabiliza VFR→CFR: el cortador acepta VFR (cada fotograma conserva su instante). | El video se codifica dos veces y parece colgado. |
| 2 | En `full` el video no se recodifica antes del corte: el corte es la única codificación. | Una codificación entera a la basura. |
| 3 | El corte escribe ya el archivo final (AAC + calidad elegida) en UNA pasada. | Una pasada extra y archivos ~4× más gordos. |
| 4 | `breath.py` mantiene la guarda `_TAIL_*` (un respiro real viene DESPUÉS de una pausa). | El volumen se cae al final de las palabras. |
| 5 | ffmpeg con `-progress pipe:1` manda stderr a un `TemporaryFile`, nunca a un PIPE sin leer. | Cuelgue real cuando se llena el buffer. |
| 6 | `pipeline.process()` manda el modo (`_stage_cfg` pone `mode=sound`). | «Solo audio» acabaría cortando silencios. |
| 7 | Los valores de `ClearCutConfig` **no** vuelven a los de v3.40 (gate -35, compand -40/-25, IA 100). | Inicios de palabra cortados y respiraciones amplificadas. |
| 8 | El detector de respiros nunca corta muestras (`out = y * gain`) ni pisa voz. | Se comería palabras. |
| 9 | El loudnorm va **siempre** en 2 pasadas con `linear=true`. | «Bombeo»: sube el ruido en los silencios. |
| 11 | ReaFIR usa recursión *decision-directed* + suelo espectral + suavizado entre bins. | Vuelve el sonido «a robot» o «a agua». |
| 12 | ReaComp y ReaFIR vienen **apagados**; la IA y los respiros **encendidos**. | Cambia el resultado de todos sin pedirlo. |
| 21 | Descargas solo por **https://**, con tamaño y **SHA-256 fijados en el código**, y el programa descargado tiene que arrancar antes de darlo por bueno. | Se descargan programas que luego se ejecutan. |
| 22 | El corte de silencios es NUESTRO (`modules/clearcut/cutter.py`). **No volver a auto-editor.** | Dejó negro el 58 % de un video sin dar error. |
| 23 | El umbral de silencio se ata al audio: entre `ruido+6 dB` y `voz−25 dB`. Nunca un valor fijo. Si el sonido es parejo (rango < 9 dB) no hay silencios y no se corta nada. | Se come sílabas enteras. |
| 24 | Al recodificar se copian las etiquetas de color. Los bordes del corte van a la rejilla del sonido y cada fotograma con su instante real (`setpts` por tramos), nunca «por número». | Video más oscuro y audio hasta 1,5 s separado. |

## Interfaz (`studio/`) y arranque

Las reglas 13, 16, 17, 18 y 20 eran de la interfaz de CustomTkinter (retirada en v5.0). Lo que
protegían sigue valiendo así:

| # | Regla | Si la rompes… |
|---|-------|---------------|
| 10 | `ClearCut.bat` se guarda con **CRLF**, y `core/preparar.ps1` en UTF-8 **con BOM** y CRLF. | cmd.exe pierde etiquetas; PowerShell 5 lee mal los acentos. |
| 14 | Las preferencias van a `core/settings.py` (carpeta del sistema), nunca dentro de la carpeta del programa. | No se guarda nada si la app está en un sitio de solo lectura. |
| 15 | Un paquete que se importa «a ver si está» se rodea con `except Exception`, no solo `ImportError`. | Una extensión rota lanza `OSError` y la app no abre. |
| 16 | Un dato, un dueño: todo cambio del proyecto pasa por `Doc` (`studio/doc.py`) y los paneles se repintan con su señal. | Dos partes de la pantalla dicen cosas distintas y no se puede deshacer. |
| 17·25 | Nada que tarde corre en el hilo de la ventana: segundos → hilo; más → proceso aparte con `studio/jobs.py`. | La ventana se congela y parece colgada. |
| 18 | Lo que tiene muchas piezas se DIBUJA en un solo widget (`timeline.py`, `library.Tiles`). | Medido en v4: 28 widgets = 5,5 s de arranque. |
| 19 | El arranque comprueba los paquetes sin importarlos (`core/setup.py`). | Segundos de espera antes de ver nada. |
| 26 | `core.utils.decimal_point()` antes de pasar números a ffmpeg/PyAV dentro del proceso de Qt. | Qt activa la coma decimal del sistema y los filtros fallan. |
| 27 | Cada archivo nuevo nace en una carpeta oculta y se mueve al terminar; un nombre ya usado se numera (`jobs.free_name`). Solo reemplaza lo que la persona eligió reemplazar. | Se pisan originales o resultados anteriores. |
| 28 | La vista previa y la exportación usan **las mismas** funciones (`compositor.py`, `audio.Mixer`). | Lo exportado no es lo que se vio. |
| 29 | Sin torch, librosa ni numba. La IA opcional va con onnxruntime en carpeta aparte (`modules/power/`). | La instalación pasa de ~700 MB a varios GB y no arranca en PCs viejos. |
| 30 | Nada con licencia que impida el uso comercial, y todo lo de otros en `core/about.PARTS` y `TERCEROS.md`. | Problema legal; `tests/test_legal.py` falla. |

**Archivos verificados que no se tocan salvo necesidad real:** `modules/clearcut/engine.py`, `modules/clearcut/breath.py`,
`modules/mixcut/engine.py`. Lo nuevo se construye **encima** (así se hizo `modules/pipeline.py`).
