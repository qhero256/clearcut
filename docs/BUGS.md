# Bugs resueltos — registro técnico

Cada fila explica la CAUSA, no solo el síntoma. Antes de "arreglar" algo que
parezca raro en el código, comprueba si ya está aquí: varias rarezas son
correcciones deliberadas.


| Bug | Causa | Fix |
|---|---|---|
| **Se cortaban las primeras palabras tras un silencio** | gate -35 dB ratio 5 + compand legacy +15 dB en graves + DFN sin límite + margen 0.3s | Preset "Voz natural": gate -48/ratio 2/release 250, compand suave, atten_lim 45, margen 0.4s |
| **Audio "feo": bombeo de volumen** | loudnorm 1 pasada = modo dinámico | 2 pasadas: medir JSON → aplicar con measured_* y linear=true |
| **Clicks cada 60 s con IA** | chunks de DFN procesados sin contexto | 1 s de solape a cada lado, se conserva solo el centro |
| **Tono alterado si sample rate ≠ 48000** | `save_audio` etiquetaba el audio DFN (48k) con el rate de exportación | Guardar a `df_state.sr()`; ffmpeg resamplea después |
| **Acortar canción rota con rubberband** | `pyrb.time_stretch` recibía ratio sin invertir (rate<1 = ralentizar) | `_time_stretch(speed=1/ratio)` común a ambos backends |
| PythoCut forzaba mono | `y.mean(axis=1)` sobre el resultado | Análisis en mono, proceso en (n, ch) con fades broadcasting |
| PicCut duplicaba al re-ejecutar | anti-colisión miraba archivos de ejecuciones previas | dedupe solo dentro del lote actual |
| Diálogo desinstalar congelaba la UI | escanear tamaños de GBs en el hilo de la UI | `cleanup_targets(with_sizes=False)` + `compute_size` en thread |
| **ClearCut.bat con finales LF** | cmd.exe puede saltarse etiquetas (`:end`) con LF puro | reescrito con CRLF |
| **Desinstalar .venv roto en Windows** | `cmd /c "…rmdir /s /q "ruta con espacios""` = comillas anidadas | .bat temporal auto-borrable en %TEMP% |
| Borrado .venv frágil en Unix | ruta interpolada en el string del shell | ruta como argumento posicional `$1` |
| ffmpeg zip no re-extraía (Windows) | `Path.rename()` falla si el destino existe | `Path.replace()` |
| Canvas alteraba la transparencia | `paste(img, box, mask=img)` mezcla el alpha con el fondo | paste sin máscara (copia exacta de píxeles) |
| **«Solo cortes» eterno / parecía colgado** | pre-estabilizaba VFR→CFR con un encode COMPLETO y luego auto-editor volvía a codificar: DOS encodes en el modo que debía ser el más rápido (~27 min para 15 min de video) | auto-editor renderiza su propia línea de tiempo a fps fijo y acepta VFR directo (verificado con SimpleScreenRecorder) → se eliminó la pre-estabilización: **2,4× más rápido** |
| **Audio PCM dentro del MP4** | auto-editor 29.x sólo escribe PCM; su `-c:a aac` falla con "Could not open encoder 'unknown'" → archivos 2-4× más grandes y reproductores que se atragantan | pasada final `_finalize_video()`: convierte a AAC y aplica la calidad elegida |
| **Modo Completo codificaba el video dos veces** | el mux recodificaba el video y auto-editor lo recodificaba otra vez al cortar | el mux usa `-c:v copy`; el único encode lo hace auto-editor |
| **El volumen se caía al final de las palabras** | el detector de respiros marcaba COLAS DE PALABRA (final de palabra apagándose): pasaban el chequeo de hueco porque tienen silencio DESPUÉS | guarda `_TAIL_*`: si hay voz tonal fuerte pegada justo ANTES (sin pausa) es cola de palabra y no se toca. Medido en audio real: 4/16 → **0/11** |
| **Riesgo de cuelgue con progreso de ffmpeg** | `stderr=PIPE` sin leerlo nunca: al llenarse el buffer del SO ffmpeg se bloquea para siempre | stderr a archivo temporal |
| **auto-editor mete 40s+ de silencio al final y se come la voz** | bug de auto-editor 29.x: con ciertos `--margin` (≥~0.4s en ese contenido) rellena el final con ceros. Dependiente de los datos, no de un flag | `_tail_silent()` detecta la cola muda; `_run_autoeditor` reintenta con margen menor y, último recurso, sin margen |
| **Respiros seguían audibles pese a quitarlos** | se atenuaban ANTES del master; el `compand` (expansión de niveles bajos) los re-inflaba hasta el nivel de la voz | desacople: DETECTAR en el limpio (donde se distinguen), APLICAR sobre el masterizado (misma longitud/sr); el compand ya no puede subirlos |
| **Resuellos fuertes no se detectaban** | `_ENERGY_BELOW_SPEECH=6` excluía respiros a <6 dB de la voz | bajado a 4 dB; chequeo de hueco + tonalidad siguen protegiendo la voz (0% de tramas de voz tocadas) |
| `import df` falla | torchaudio 2.x eliminó APIs | Shim + df/io.py con soundfile |
| Audio loop sucio al inicio | Crossfade intro→loop_body | Solo `np.concatenate` |
| Clicks en compresor | `compand attacks=0` | `attacks=0.003` |
| `rubberband-cli` RuntimeError | `except ImportError` no capturaba | `except Exception` + fallback librosa |
| Instalador "✔ OK" falso | `_done()` asumía éxito | Re-ejecuta `full_check()` |
| deepfilternet → Rust | sin wheel Python 3.12 | `_ensure_rust()` auto-descarga rustup |
| CTkToplevel en blanco (Linux) | `grab_set()` antes de render | `after(120, grab_set)` |
| `import deepfilternet` falso-positivo | módulo real es `df` | `_CLEARCUT_IMPORTS` usa `"df"` |
| Instalador abortaba al primer error | `raise` inmediato | fallos acumulados, reporte al final |
| `e` en lambda tras except | Python 3 borra `e` | `err_msg = str(e)` antes |
| O(n²) con audio largo | comparación de todos los beats | límite 400 beats |
| **Modo "Solo cortes" se quedaba pegado (bloqueaba UI)** | `_run_autoeditor` usaba `subprocess.run(capture_output=True)` síncrono sin reportar progreso + re-codificación redundante de video previa con ffmpeg ("Estabilizando video") | `cuts_only` ejecuta `auto-editor` directamente sobre el archivo de entrada (re-codificación única) con fallback a ffmpeg solo si falla; `_run_autoeditor` usa `Popen` leyendo stdout en tiempo real y reportando porcentaje continuo a la UI |

---


---

## v4.40 (2026-07-28)

| Síntoma | Causa real | Corrección |
|---------|-----------|------------|
| El botón de idioma tapaba el nombre de la app | La cabecera pedía ~996 px (logo + título + idioma + Donar + Acerca de + Desinstalar + estado de deps) en una ventana de 980 px, así que el título se recortaba | Los botones de uso esporádico bajaron a una **barra de pie**. Arriba solo quedan logo, nombre, idioma y tema: ~190 px fijos a la derecha. Verificado sin solapes a la anchura mínima (880 px) |
| «Solo audio» cortaba silencios si el llamante olvidaba poner `cfg.mode` | `pipeline.process()` recibía `sound` pero **nunca lo aplicaba** a la config; se fiaba de que el panel ya lo hubiera hecho | `_stage_cfg()` fuerza `mode=sound`. `sound` es ahora la única fuente de verdad. Lo detectó la matriz de pruebas, no la app |
| ReaFIR/Audacity suenan «a robot» o «a agua» al quitar ruido | *Musical noise*: al restar el ruido bin a bin, algunos bins sobreviven por azar y aparecen/desaparecen en cada cuadro | `reafir.py` usa las tres curas estándar: SNR a priori con recursión *decision-directed* (Ephraim–Malah, α=0.98), suelo espectral en vez de restar a cero, y suavizado de la ganancia entre bins vecinos. Medido: flujo espectral en tramo mudo 0.4499 → 0.4498 (sin disparo), ruido −18,0 dB, voz −0,0 dB |
| La IA (DeepFilterNet) tarda más que el propio video en equipos modestos | No había forma de saltársela: `df_atten_lim=0` significa «máxima fuerza», no «apagada» | `enable_ai` en la config y su interruptor en la cadena de efectos. Con la IA apagada el audio pasa directo a ReaFIR |

### Cosas que NO eran bugs

- **Partir un video no da trozos exactos al segundo.** `-f segment` corta en el
  fotograma clave más cercano. Cortar al segundo exigiría recodificar el video
  entero, que es justo lo que se quiere evitar. Camtasia y Filmora hacen lo mismo.
- **Pedir 1080p a un video de 900 px lo deja en 900 px.** `min(ih,H)` nunca
  agranda. Verificado: fuente de 960 px pidiendo 4K → sigue en 960 px.

---

## v4.41 (2026-07-29) — rendimiento y rediseño

| Síntoma | Causa real | Corrección |
|---------|-----------|------------|
| «La app tarda muchísimo en abrir y se recarga al cambiar opciones» | **Medido:** construir los cuatro paneles costaba **40,6 s** (ClearCut 15,2 s / 645 widgets, Ayuda 20,2 s / 581). Y cambiar de idioma reconstruía los cuatro. El culpable NO era CustomTkinter: un `tk.Label` puro tarda lo mismo o más; el coste está en **colocar** widgets, y un `CTkFrame` cuesta ~41 ms | (1) **Pestañas perezosas**: cada panel se construye la primera vez que se abre. (2) **La ventana se dibuja antes** que el panel principal (`after(30)`), con un «Cargando...». (3) La **Ayuda pasa a un solo cuadro de texto con etiquetas** de formato: 581 widgets → 3. (4) La lista de módulos **no usa un marco por fila**. (5) La fila de audio externo y el registro **solo se crean si se usan**. Resultado: ventana visible en **3,0 s**, todo listo en **~9,6 s**, Ayuda en **0,43 s** |
| Todos los ajustes apretados en un scroll de ~140 px | Tres filas fijas (archivo+onda, scroll, transporte) donde las fijas se comían la altura | Diseño **maestro-detalle**: lista de módulos a la izquierda, mandos del módulo elegido a la derecha con toda la altura. Onda y registro plegables |
| La Ayuda no reventaba pero el panel sí al abrirlo | El método auxiliar se llamaba `_w`, y **tkinter usa `self._w` para guardar la ruta interna del widget**: quedaba pisado por una cadena y saltaba `'str' object is not callable` | Renombrado a `_ins`, con el aviso escrito al lado |
| El pie se habría recreado en cada cambio de pestaña | Al insertar los métodos nuevos, el bloque del pie quedó **dentro de `_on_tab_change`**. Compilaba y arrancaba bien: solo se notaría al usarlo | El pie vuelve a `_build_ui`. Hay una prueba que comprueba que no vuelve a pasar |
| Guardar con el mismo nombre que la entrada corrompía el archivo | ffmpeg leía y escribía el mismo archivo a la vez | Guarda en `pipeline.process()` **y** aviso en el panel antes de empezar |
| Traza fea al cerrar la app mientras se comprueban dependencias | El chequeo tarda ~10 s en segundo plano; si mientras tanto se cambiaba el idioma, la etiqueta ya no existía | `_on_deps_checked` comprueba `winfo_exists()` |
| La onda salía en blanco si elegías el archivo con la onda plegada | Solo se dibujaba al elegir archivo | Se guarda la ruta pendiente y se dibuja al desplegar |

## v4.42 (2026-07-29) — interruptores, scroll y auditoría multiplataforma

| Síntoma | Causa real | Corrección |
|---------|-----------|------------|
| «Los mandos de cada módulo no caben» | Solo la lista de la izquierda tenía scroll. El panel de mandos era un `CTkFrame` normal: el ecualizador (7 mandos) y Exportación (8) se salían por abajo sin forma de llegar a ellos en una ventana pequeña | El panel de detalle pasa a `CTkScrollableFrame`. Al cambiar de módulo se vuelve arriba (`yview_moveto(0)`), para no abrir uno nuevo por la mitad |
| **La rueda del ratón no movía NINGÚN scroll en Linux** | CustomTkinter solo engancha `<MouseWheel>`, que es lo que mandan Windows y macOS. X11 manda `<Button-4>`/`<Button-5>`: en Linux había que arrastrar la barra a mano | `ui/scroll.py`: `enable_wheel()` engancha los botones 4/5 con `bind_all` y usa el mismo `check_if_master_is_canvas` de CTk para saber sobre qué zona está el puntero. En Windows y Mac no hace nada |
| «Para activar cada opción hay que darle al check, feo» | La casilla no dice qué hace: hay que saber que marcarla es lo que enciende el módulo | La lista usa un botón que pone **ON** u **OFF** con todas las letras, y al abrir un módulo sale un interruptor grande **⏻ ENCENDIDO / ⏻ APAGADO**. Los dos comparten la misma variable y se repintan solos con un `trace_add`, así que da igual cuál toques |
| El desinstalador dejaba restos y fallaba a medias en Windows | (1) El idioma se guardaba en `AutoSuite/.lang`, dentro del programa, y nadie lo borraba. (2) `shutil.rmtree` peta con `PermissionError` en los archivos de solo lectura que deja pip. (3) El `.bat` esperaba 3 s y la app tarda 3 s en cerrarse: el borrado del venv caía justo encima del cierre | (1) Las preferencias van a la carpeta de configuración del sistema (`core/settings.py`) y son un item más del desinstalador. (2) `_force_remove` quita el atributo de solo lectura y reintenta (`onexc` en 3.12+, `onerror` antes). (3) El `.bat` espera 10 s y reintenta tres veces; en Unix, 8 s |
| Un paquete a medio instalar dejaba el pie en «Verificando...» para siempre | `_check_imports` y `torch_installed` capturaban solo `ImportError`, pero una extensión compilada rota (torch, deepfilterlib, soundfile) lanza `OSError` y reventaba el hilo | Se captura `Exception`: el paquete se cuenta como ausente, que es justo lo que es |
| ffmpeg descargado que no ejecuta en Linux ARM | La URL era fija a `amd64`. En un portátil ARM o una Raspberry el binario no arranca: «cannot execute binary file» | `_linux_ffmpeg_build()` elige amd64 / arm64 / armhf / armel / i686 según `platform.machine()` |
| En macOS la app no leía la duración de ningún archivo | El zip de evermeet.cx trae **solo** ffmpeg: ffprobe va en otro zip aparte y no se descargaba. Sin ffprobe, `get_metadata()` devuelve 0 s | Se descarga el zip de ffprobe también. Y hay `check_ffprobe()`: si falta, sale en las dependencias que faltan en vez de fallar en silencio |
| Partir en trozos no hacía nada, sin avisar | Sin ffprobe la duración es 0, y `duration <= seg + 1` daba «no hay nada que partir»: salía un solo archivo y el usuario lo descubría buscando los trozos | `split_file()` lanza un error claro si no puede leer la duración |
| Partir un archivo con «%» en el nombre rompía ffmpeg | El muxer de segmentos usa el patrón `_parte%02d`: un «%» en el nombre del usuario se interpreta como numeración | Con «%» en el nombre se parte trozo a trozo, sin patrón |
| PyTorch se llevaba 2-3 GB de disco sin usarlos | `pip install torch` a secas trae la build con CUDA, con todas las wheels de NVIDIA, aunque no haya GPU NVIDIA | `_torch_index_url()`: si no aparece `nvidia-smi`, se instala desde el índice de CPU (~200 MB). Con GPU NVIDIA no cambia nada |
| La onda salía como un bloque macizo | El «cuerpo» RMS usaba `np.maximum.reduceat(y*y)`, que es el pico otra vez: tapaba la onda entera | RMS de verdad: `np.add.reduceat(y*y) / nº de muestras` |
| Un fallo al arrancar soltaba una traza de Python | Sin `python3-venv` (Debian/Ubuntu) o sin `python3-tk`, lo que salía era `CalledProcessError` o `No module named _tkinter` | `main.py` los detecta y dice el comando exacto que hay que ejecutar |
| Con `xdg-open` ausente no se abría la vista previa | Linux mínimo o escritorio ligero | Se prueban `xdg-open`, `gio open`, `gnome-open` y `kde-open`; si no hay ninguno, se dice la ruta del archivo |
| Ventanas negras de consola en Windows al instalar | `Popen` sin `creationflags` en pip, rustup y los gestores de paquetes | `CREATE_NO_WINDOW` en los tres |
| La app no arrancaba si su carpeta era de solo lectura | `core/utils.py` creaba `.tools/` al importarse; en Archivos de programa, /opt o una unidad de red eso lanza `PermissionError` durante el import y no arranca nada | El `mkdir` va dentro de try/except: sin `.tools` solo se pierde la descarga de binarios, y de eso ya avisa el instalador |
| Textos en español con la app en inglés | El diálogo de desinstalación, el subtítulo de «Acerca de» y las etiquetas del desinstalador no pasaban por `t()` | Traducidos. `tools/i18n_check.py` ahora también lee `installer.cleanup_table()`, los nombres cortos de la cadena y `EXTRA_PANES`: 389 textos, 0 sin traducir |

## v4.43 (2026-07-29) — que no parezca colgada

| Síntoma | Causa real | Corrección |
|---------|-----------|------------|
| «Al cambiar el idioma o el tema se queda quieta y parece colgada» | Es real, no una impresión: cambiar el idioma reconstruye la interfaz entera y cambiar el tema repinta todos los widgets. En un i5 de 2013 eso son varios segundos con la ventana congelada. Lo único que había era `cursor="watch"`, que casi no se nota | `ui/loading.py`: capa a pantalla completa con título, **la etapa concreta** en la que va y una barra que avanza. Se muestra ANTES de empezar (con `after(40)`; si no, ni se llegaría a pintar) y se cierra al terminar |
| Una barra «indeterminada» normal tampoco se movería | El trabajo pesado ocurre en el hilo de la interfaz: mientras dura, **ningún `after()` de tkinter se ejecuta**, así que cualquier animación automática se congela igual que el resto | Quien construye llama a `loading.pump("etapa")`, que mueve los puntos, avanza la barra y repinta. Medido en el arranque: **7 actualizaciones visibles**, barra de 0,14 a 0,74 |
| Riesgo de pulsar botones de una pantalla a medio construir | Repintar con `update()` procesa también los clics pendientes | Se repinta con `update_idletasks()`: redibuja pero no entrega eventos de ratón |
| Parpadeo de dos avisos al cambiar de idioma | `_build_ui()` programa el panel con `after(30)`, así que el aviso del idioma se cerraba y el del panel abría otro justo después | El cambio de idioma construye el panel él mismo, y `_ensure_panel` reutiliza la capa que ya esté a la vista (`loading.active()`) |
| La onda se quedaba con los colores del tema anterior | Se dibuja a mano sobre un `tk.Canvas`, así que CustomTkinter no la repinta al cambiar de tema: solo se arreglaba al cambiar el tamaño de la ventana | El botón ☀/☾ llama al `redraw()` de la onda después de cambiar el modo |
| Traza «main thread is not in main loop» al cerrar | El hilo del chequeo de dependencias (~10 s) llamaba a `self.after()` con la ventana ya destruida | Envuelto en try/except: si no hay ventana, no hay a quién avisar |

## v4.44 (2026-07-30) — velocidad, cuelgue al cambiar de idioma y seguridad

| Síntoma | Causa real | Corrección |
|---------|-----------|------------|
| «Se demora mucho en cargar» | **Medido:** la lista de módulos eran 28 widgets de CustomTkinter (un interruptor y un nombre por fila) y costaba **5,5 s de los 9** que tardaba la pantalla principal. Cada widget con fondo redondeado lleva su propio Canvas: medido, un `CTkButton` cuesta 2,3× lo que una etiqueta simple | `ui/fxlist.py`: las 14 filas se dibujan en **un solo Canvas** (3 widgets en total), como hacen REAPER, Audition y Audacity con sus listas. Panel: **12,9 s → 1,5 s**, widgets 207 → 113 |
| Cada clic en un selector daba un tirón | `_refresh_state()` reconfiguraba 28 widgets y rehacía el `grid` entero: **1,25 s medidos por llamada** | Con la lista en Canvas es un repintado: **13 ms** |
| El arranque competía consigo mismo | `full_check()` **importaba** torch, librosa y deepfilternet solo para saber si estaban: **12,7 s y ~500 MB de RAM** en un hilo, mientras la ventana se construía en un equipo de 2 núcleos con 500 MB libres | `_check_imports(deep=False)` usa `find_spec`: mira si el paquete está sin ejecutarlo. **12,7 s → 0,02 s**. El chequeo profundo se mantiene justo antes de procesar, que es cuando importa saber si la librería FUNCIONA, y además arranca 300 ms después de que la pantalla esté lista |
| **Recuadros negros detrás del texto del aviso de carga** | Una etiqueta con `fg_color="transparent"` obliga a CustomTkinter a adivinar el color del padre. Esa detección falla cuando el widget se crea y se pinta en mitad de un bloqueo — que es exactamente lo que hace la capa de «Cargando» — y pintaba el fondo de la ventana | Cada etiqueta de la capa lleva su color escrito (`fg_color` y `bg_color` explícitos) |
| **La app se quedaba pegada al cambiar de idioma** | El trabajo iba en `after(40, lambda: (work(), loading.done()))`. Si `work()` lanzaba una excepción, **`done()` nunca se llamaba**: la capa se quedaba puesta para siempre y había que matar la app | `try/except/finally` de verdad (la capa se cierra pase lo que pase, con la traza en consola), se suelta la captura del ratón que deja el menú desplegable antes de destruirlo, y el retardo sube a 120 ms para que el menú se desmonte del todo |
| Si algo más volviera a dejar la capa puesta | No había red de seguridad | **Vigilante**: el latido de la capa comprueba si el bucle de la interfaz está libre; si lleva 6 s así sin que nadie avise, se cierra sola. Si el latido corre, no hay nada bloqueando: o terminó o murió |
| «invalid command name ..._poll» en la consola al cerrar | Relojes `after` (sondeo de la cola, cronómetro, aviso de donación) disparándose con el widget ya destruido | Se guardan los identificadores y se cancelan en `destroy()`. Además, al cerrar se cancelan **todos** los pendientes (`after info`): CustomTkinter deja el suyo, `check_dpi_scaling`, que se reprograma solo y nunca se cancela |
| Y al cancelarlos todos, `can't delete Tcl command` | `after_cancel()` cancela **y** borra el comando Tcl; después tkinter intenta borrarlo otra vez al destruir el widget | Para la limpieza masiva se usa `tk.call("after", "cancel", id)`, que solo cancela |
| Descargas de binarios que luego se ejecutan | `_download_file` aceptaba cualquier URL. Por http:// cualquiera en la misma red podría sustituir ffmpeg o rustup | Solo se admite **https://**, y el ffmpeg descargado tiene que **arrancar de verdad** (`ffmpeg -version`) antes de darlo por bueno — eso además caza la build de arquitectura equivocada |
| El instalador de Rust se escribía en una ruta fija del home | Un archivo que se va a ejecutar, en una ruta predecible: otro proceso del equipo podría cambiarlo entre la escritura y la ejecución | Carpeta temporal privada (permisos 700), borrada después |
| Extracción de archivos comprimidos | El tar se extraía sin filtro y el zip recomponía la ruta a mano | `filter="data"` en tar (rechaza enlaces, dispositivos y rutas absolutas) y se usa la ruta ya saneada que devuelve `zipfile.extract()` |

## v4.45 (2026-07-30) — el corte de silencios, rehecho

El usuario procesó una grabación real de 890 s en modo «Solo cortes» y el
resultado fue inservible: voz cortada, partes en negro y todo más oscuro. Medido
sobre sus archivos (`Temp/antes.mp4` → `Temp/despues.mp4`):

| Medida | Entrada | Salida rota |
|---|---|---|
| Fotogramas negros (YAVG < 16) | **0 %** | **58 %** |
| Brillo medio / máximo | 52,5 / 210,7 | 17,2 / 56,4 |
| Voz (detectada a −45 dB) | 604 s | 331 s |
| Bitrate de video a partir del minuto 4 | — | 150 B/fotograma (= negro codificado) |

| Síntoma | Causa real | Corrección |
|---------|-----------|------------|
| **«Partes en negro y todo se ve oscuro»** | El renderizador de auto-editor 29.x escribió el video bien los primeros 240 s y **negro el resto**. No es corrupción: el archivo decodifica limpio y el bitrate se desploma a 150 B/fotograma, o sea que codificó negro de verdad. No dio ningún error. Con un recorte de 120 s del mismo archivo NO se reproduce: falla solo en archivos largos, y depende de los datos | Se deja de usar el renderizador de auto-editor. `modules/clearcut/cutter.py` corta con **un solo pase de ffmpeg** (`select`/`aselect` + `setpts`). Verificado sobre el archivo real de 890 s: **0 % de fotogramas negros**, brillo medio 60,1 y máximo 210,7 — el mismo que la entrada |
| **«La voz sale cortada y acelerada»** | El umbral de auto-editor es FIJO: 4 % de amplitud = −28 dBFS. El audio del usuario venía de Adobe Podcast, con el suelo de ruido en **−70,8 dB** y la voz en −15,9. Todo lo que hablaba por debajo de −28 dB (sílabas suaves, finales de palabra) lo consideraba silencio y lo borraba: **604 s de voz se quedaron en 331 s** | El umbral se ata al audio real: se mide el suelo de ruido (percentil 10) y el nivel de voz (percentil 95), y el valor del usuario se obliga a caer entre `ruido+6 dB` y `voz−25 dB`. En ese archivo da **−40,9 dB** en vez de −28, y conserva 588 s en vez de 515 |
| El resultado podía verse con otro color | Al recodificar sin copiar las etiquetas de color, el archivo sale «sin marcar» y cada reproductor adivina el espacio de color | `_color_args()` copia `color_range`, `color_space`, `color_transfer` y `color_primaries` del original |
| Desfase de audio y video al final | Al cortar, los tiempos del video se reconstruyen por número de fotograma. Usando los fps *declarados* del archivo, el ritmo real de los trozos conservados no cuadra: **0,70 s de desfase** al final de un video de 15 min | `output_fps()` cuenta cuántos fotogramas caen de verdad dentro de los trozos elegidos (leyendo paquetes, ~1 s) y calcula el fps exacto. Desfase medido: **0,70 s → 0,02 s**. **Sustituido en v5.0** (ver abajo): contar fotogramas también se desviaba con cortes a mitad de fotograma y con ritmo variable |
| Un fallo del corte podía pasar desapercibido | No se comprobaba nada del resultado | Tras cortar se compara la duración real con la esperada; si se desvía más de un 2 % se lanza error en vez de guardar algo malo en silencio |
| **La app se congelaba minutos al pulsar «Procesar»** | `_check_ready()` llamaba a `clearcut_check()`, que importa torch + deepfilternet de verdad: **12 a 32 s medidos**, y encima en el hilo de la interfaz. Ese era todo el «congelado» | El chequeo se hace en el hilo de trabajo, con la barra ya en marcha y el mensaje «Comprobando que estén las librerías...» |
| Ampliar una imagen pequeña se veía mal | El escalado por pasos que había enfocaba en CADA paso, y eso acumula halos y realza los bloques del JPEG | Pasos de 2× + **un solo** enfoque con umbral alto (12), que solo toca bordes de verdad. Elegido comparando 8 variantes contra el original: bloques visibles 1,15 → **1,10** (el original marca 1,12) y nitidez 1,74 → **1,81** |

**Se retira la dependencia de auto-editor.** Ya no se instala ni se comprueba: el
corte es nuestro. Un paquete menos que compilar y una fuente menos de fallos
silenciosos.

## v5.0 (2026-12-22) — editor propio en Qt 6

| Síntoma | Causa real | Corrección |
|---------|-----------|------------|
| **La app no abría** | Los enlaces del `.venv`, dentro del disco NTFS, eran del controlador antiguo (`IntxLNK`) y el nuevo (`ntfs3`) no los entiende. Además no deja cargar en memoria archivos `.so` comprimidos | El entorno vive en la carpeta de datos del usuario (`core/paths.py`). Los programas y bibliotecas que se ejecutan se copian a `bin_dir()` |
| **Qt se cerraba sin decir nada en Linux** | Falta `libxcb-cursor`, que Qt 6 exige y casi ninguna distribución trae. Las pruebas sin pantalla no lo ven | `core/screen.py` lo comprueba y carga la copia que trae la app (`assets/linux/`) |
| **Los filtros de ffmpeg fallaban solo dentro de la app** | Qt activa el idioma del sistema y en español los números pasan a llevar coma: ffmpeg lee `0,5` como dos valores | `core.utils.decimal_point()` en `FramePool`, `Mixer` y `render.export` |
| Las letras en negrita salían dobles o deformes | En una fuente variable, `setWeight(Bold)` engorda otra vez lo que ya es negrita | Se fija el eje: `QFont.setVariableAxis(QFont.Tag("wght"), 700)` sin tocar el peso |
| El teclado dejaba de responder tras la pantalla completa | X11 no devuelve el foco a la ventana | `activateWindow()` al volver |
| **«Quitar silencios» fallaba con música o ruido continuo** | Si el sonido es parejo, el suelo de ruido y la voz se confunden y el umbral lo corta todo | Con un rango (p95−p10) menor de 9 dB y nivel por encima de −55 dB no hay silencios: se conserva entero |
| El salto al alargar música se notaba | Saltaba entre pulsos parecidos, pero en otro tiempo del compás | Los saltos son de compases enteros (`remix._bar`), con recargo 0,5 a los que no lo son |
| **El segundo trabajo borraba el resultado del primero** | Dos trabajos en cola sobre el mismo archivo calculaban el mismo nombre de salida antes de que existiera ninguno. Y los acompañantes (voz y música separadas, copia WAV) pisaban los de otra vez | `jobs.free_name(ruta, ocupados)`: se numera. Solo se reemplaza el nombre que la persona eligió |
| **PicCut podía escribir encima de las fotos originales** | Si la carpeta de salida era la de entrada, el nombre coincidía | El motor nunca escribe sobre un archivo de la entrada |
| En inglés, `0,5` se leía como 5 | `QLocale` seguía al sistema y no al idioma de la app | `style.apply` fija el idioma y la caja de números acepta coma y punto |
| La música añadida con un video quedaba detrás de él | Cada archivo se ponía donde acababa el anterior | Si se añaden juntos, el sonido va debajo desde el inicio del primer video |
| Las pruebas cortas dejaban archivos para siempre | Iban al temporal del sistema con nombre fijo | `core.utils.session_tmp()`: carpeta privada que se borra al cerrar |
| Con DirectML, la voz separada salía mal | DirectML calcula mal una operación de Demucs, sin dar error | `dml=False` en `modules/power/stems.py`: usa el procesador |
| PowerShell 5 leía mal los acentos de `preparar.ps1` | Sin BOM supone la codificación antigua | El archivo va en UTF-8 con BOM y CRLF |

**Primera ronda de revisión** (todo con su prueba en `tests/`):

| Síntoma | Causa real | Corrección |
|---------|-----------|------------|
| **Imagen y voz se separaban al cortar** (1,56 s tras 205 cortes a 25 fps; 13,9 s con ritmo variable) | Los fotogramas se repartían «por número» y los bordes de los trozos no eran los mismos para la imagen que para el sonido | Cada fotograma conserva su instante real (`setpts` por tramos), los bordes se ajustan a bloques de 64 muestras y `fps` rellena. `output_fps()` ya no cuenta: usa el ritmo del original o, si es variable, el habitual que no pierde ninguno |
| Sonido que empieza después que la imagen (OBS, móvil) salía adelantado y se cortaba fuera de sitio | Se ignoraba el instante de inicio del sonido | `core.utils.FROM_ZERO`: silencio delante hasta igualarlos, al medir y al cortar |
| **El corte fallaba con ffmpeg 9** (el que usan Windows y Mac) | Quitaron `-filter_complex_script` | `cutter._script_flag()` mira cuál entiende. Las pruebas se pasan con los dos (`probar.sh --ffmpeg-propio`) |
| WebM, WMV, FLV y algunos AVI fallaban en el modo por defecto | Se copiaba el video tal cual a un MP4 que no admite ese formato | Se recodifica solo cuando el MP4 no lo admite |
| **Se perdía el resultado y decía «¡Listo!»** | Un nombre de salida que empezaba por punto se tomaba por temporal | `jobs._place` distingue el temporal del nombre elegido |
| Videos de móvil tumbados en los bucles y con el recorte al revés | La rotación va en los datos del archivo, no en la imagen | Se gira al leer; `media.py` cambia los lados del recorte según el giro |
| Fotos de 16 bits casi blancas y JPEG de imprenta con otros colores | Pillow recorta en vez de escalar; se guardaba RGB con el perfil CMYK | Se dividen entre 257; CMYK se convierte y no hereda el perfil |
| **Un paquete dañado congelaba el resto del clip** | Tras el error, el lector de PyAV ya había terminado | Se lee y decodifica paquete a paquete |
| **Los emojis no se veían** | Un emoji en color no tiene contorno. Peor: pedírselo a Qt (`addText`) estropea ese motor de letra y desde ahí salen vacíos | `compositor._in_color` lo dibuja en blanco aparte y mira si sale de otro color; los emojis van con `drawText` |
| Un video con transparencia se veía de un color y se exportaba de otro | La copia directa se salta el fondo | No se usa si el formato lleva transparencia |
| Un destello en los cortes | `at()` comparaba decimales sin tolerancia: salía un fotograma ya recortado | Tolerancia de una décima de milisegundo |
| **Un proyecto dañado cerraba la app de golpe** | Un color imposible lanzaba un error con el pintor de Qt abierto | Colores y números validados al abrir; siempre `with QPainter(...)` |
| **Un proyecto ajeno podía conectarse a la red** | Se buscaba `://`, y `tcp:` o `cache:http:` no lo llevan | Solo se admiten rutas locales absolutas. Una lista local con direcciones de internet tampoco sale: ffmpeg no deja que un archivo local abra la red (comprobado) |
| Los subtítulos automáticos no oían nada | El proceso aparte renumeraba los clips y no encontraba los suyos | `from_dict(keep_ids=True)`; si no llega nada, no se borran los que había |
| Un trabajo largo aplicaba su resultado al clip o al proyecto equivocado | Miraba lo elegido al TERMINAR | Se guarda al lanzar y se comprueba al volver |
| Esc borraba la grabación | Cancelar no preguntaba | Pregunta si guardar; si el micrófono no da nada, lo dice |
| Mover el cursor costaba 168 ms con proyectos grandes | Se buscaba el vecino de cada clip, también de los que no se ven | Solo los visibles: 17-59 ms con 200 clips y 500 subtítulos |
| Supr o deshacer en pleno arrastre: los clips reaparecían | El arrastre seguía vivo | `timeline.cancel()` antes de cambiar el proyecto |
| Espacio, flechas y Supr hacían otra cosa con el foco en un botón | Los atajos de la ventana iban primero | Se cede la tecla al control que la usa (`ShortcutOverride`) |
| A 1024×600 los nombres del panel izquierdo salían cortados | La altura mínima contaba solo el icono | En ventanas bajas el nombre va al lado del icono |
| Deshacer tras escribir borraba el texto entero | Lo escrito aún no era un paso | Se confirma lo pendiente antes de deshacer |

**Segunda ronda de revisión** (lógica y seguridad, y uso como una persona; todo con su prueba en `tests/`):

| Síntoma | Causa real | Corrección |
|---------|-----------|------------|
| **Exportar con un archivo perdido daba un video en negro y decía «¡Listo!»** | Nadie miraba si los archivos seguían ahí | `ExportDialog.go` pregunta antes, dice cuáles faltan y cómo arreglarlo |
| **Al reordenar los clips, la música de fondo se iba con el primero** | `anchors()` pegaba todo sonido al clip sobre el que empieza | El sonido que sigue más allá de su clip no es de ese clip (`model.anchors(order=…)`) |
| **El texto cambiaba de líneas entre el visor y lo exportado** (rompía la regla 28) | Las letras se medían a cada tamaño y el ancho se redondea distinto | `compositor._draw_text` mide siempre a 1080 (`REF`) y escala |
| En vertical (9:16) los títulos se salían de la pantalla | El tamaño iba con el alto del lienzo | Va con el lado corto; una palabra que no cabe achica la letra |
| Título recién puesto: no se veía, y al escribir se cortaban clips | El cursor quedaba en su primer instante (aún entrando) y el teclado seguía en la ventana | `library.edit_text`: cursor donde ya se ve y foco en el texto |
| La segunda «S» no cortaba | Quedaba elegido un clip de otra pista | `doc.split` deja elegido el trozo de la pista principal |
| Tras importar, Supr borraba todo lo añadido | Quedaban elegidos todos | Solo el primero, y la línea de tiempo se ajusta al ancho |
| Sin internet decía que «no existe» el paquete | Es lo que contesta pip | `components._offline()`; los errores de la página y del disco, aparte |
| En pausa la imagen quedaba borrosa | Se pinta pequeño al mover el cursor y no se repetía | `player._video_loop` la repite entera a los 0,15 s |
| Raya negra de un píxel a 480p | 854 × 480 no es 16:9 exacto | Se llena si la diferencia es menor del 1 % |
| Cambiar un archivo perdido solo arreglaba un trozo | Cada trozo guarda su ruta | `doc.replace` cambia todos los que usaban el que ya no existe |
| El panel de textos enseñaba un solo estilo en un portátil | Miniaturas 14 px más anchas de lo que cabía en dos columnas | Miniaturas de 104 y los dos botones en una fila |
| Un proyecto ajeno con `\\equipo\carpeta` hacía que Windows se conectara a ese equipo | Se miraba solo `\\` al principio; `/\` y `//` valen igual | `model.local/server` con expresiones regulares; una carpeta de red nueva se pregunta (`Strangers`) |
| La voz limpia o el recorte se perdían si el disco no estaba conectado | Se vaciaba el dato al no encontrar el archivo | Se conserva; mientras, suena y se ve el original |
| Dos dobles clics rápidos abrían dos ventanas sobre el mismo autoguardado | Las dos miraban antes de que ninguna escuchara | Candado al arrancar (`app._only`) |
| Un nombre de archivo que no es UTF-8 impedía guardar | `json` escribía un carácter imposible | `ensure_ascii=True` y nombre alternativo |
| Con el disco lleno se cerraba sin guardar, y la grabadora no acababa | El fallo del autoguardado no se decía; el hilo muerto parecía vivo | `doc.unsaved` con un aviso; `_Pipe.active` mira el hilo |
| Un nombre con `<img …>` se pintaba como página en los globos | Qt interpreta HTML en los globos de ayuda | `style.plain()` en todo globo que no sea texto fijo |
| Dos instalaciones a la vez dejaban el entorno roto, y no se arreglaba nunca | Sin turno ni comprobación | `setup._turn()` (candado) y reparación con `--force-reinstall` |
| Cancelar una descarga dejaba hasta 1,6 GB | Cancelar mata el proceso | `components.sweep()` al abrir, si nada está descargando |

**Tercera ronda de revisión** (los arreglos de la segunda, mirados por otro revisor, más un arranque real; todo con su prueba):

| Síntoma | Causa real | Corrección |
|---------|-----------|------------|
| **Elegir «x.mp4», pasar a MP3 y exportar podía reemplazar un «x.mp3» ajeno sin preguntar** (rompía la regla 27) | `ExportDialog.out()` cambiaba la extensión del nombre elegido sin mirar si existía | Solo se reemplaza el archivo que la persona eligió; con otra extensión, se numera |
| **Con la ventana colgada, abrir ClearCut otra vez no hacía nada** y los archivos se perdían | El sistema acepta la conexión aunque la otra copia no atienda | La ventana abierta tiene que saludar (`_listen`); si no, `_hand_over` no lo da por entregado |
| El trabajo de esa segunda ventana no se ofrecía nunca al volver | Su rescate lleva otro nombre (`recuperar-<pid>`) | Cada una con su candado; `app._orphan` adopta el más nuevo sin dueño |
| Con un cuadro de preguntas abierto, los archivos que llegaban se tiraban; al recuperar, también el que abrió la app | Se descartaban en vez de esperar | Entran al cerrar la pregunta o después de recuperar |
| Un texto muy alto salía más pequeño al exportar en 4K (regla 28) | La imagen topa en 8192 px y ese tope no llegaba a la medida | `setDevicePixelRatio` lleva la escala real a `geometry` |
| Estirar el ancho de un texto a tope lo dejaba en una línea que se salía | `wrap = 2` significa «sin partir» | Al arrastrar, 1,99 como mucho |
| Un texto pegado de una web no se partía en líneas | Trae espacios «duros» (`\xa0`) | Todo espacio cuenta como espacio al dibujar |
| Sacar un clip de la principal descolocaba la narración larga | `anchors(order=True)` valía para cualquier arrastre | Solo cuando se cambia el orden dentro de la principal |
| Video y música soltados juntos pasado el final quedaban separados | El video se pegaba al último y la música no | `insert_main` nunca más allá del final |
| Subtítulos nuevos encima de los viejos (pista con candado); de dos que coincidían, uno desaparecía | `remove` respeta el candado; sin sitio, se descartaba | Se cambian todos; los que coinciden van en el mismo cartel |
| Un .srt sin líneas en blanco metía números y tiempos en el texto; `&amp;` salía tal cual | Se partía por líneas en blanco | `subs.read` parte por los tiempos y entiende los signos de página web |
| Quitar un texto juntaba los clips de una principal con candado; un micrófono que no responde daba error al parar | Faltaba mirar el candado y el plazo | Se miran los dos |
| [sin probar en Windows] Reparar la instalación podía fallar | El programa que esperaba tenía cogidas las piezas de Qt que había que cambiar | `setup.damaged` lanza la reparación y se cierra |

**Cuarta ronda, antes de publicar** (lo que vería un desconocido al instalar, usar y quitar; con su prueba en `test_core.py` y
`scripts/probar_instalacion.py`):

| Síntoma | Causa real | Corrección |
|---------|-----------|------------|
| **En Windows podía ejecutarse un `ffmpeg.exe` que estuviera junto al video** (CWE-427) | Windows busca cada programa antes en la carpeta de trabajo que en las suyas, y al soltar un archivo sobre el lanzador esa es la del archivo | `main.py` pasa a `%SystemRoot%`, donde solo escribe el administrador; `explorer` y `cmd`, por ruta completa |
| Desinstalar dejaba cosas: los ajustes de Windows, la carpeta vacía, temporales y el canal de un cierre brusco | Se borraba una lista corta escrita a mano | `uninstall.traces()` y los guiones `uninstall.*` borran lo mismo; la prueba compara antes y después |
| Python dejaba su ficha en el registro de Windows | `uv` la escribe si no se le dice lo contrario | `UV_PYTHON_INSTALL_REGISTRY=0` |
| Desinstalar en Windows no hacía nada si la carpeta de usuario llevaba «&» o paréntesis | La ruta iba dentro de la orden de `cmd` | Va en una variable (`CC_BAT`) |
| En Windows con Git instalado se borraba sin esperar a que la app se cerrara | El `find` de Git iba antes que el de Windows en el `PATH` | El `.bat` trabaja desde `System32` |
| En Mac se borraba el entorno con la app todavía en marcha | No esperaba al cierre | Espera al proceso y después borra |

### Vistos al probar en Windows y Mac de verdad (GitHub Actions, 2026-12-23)

| Síntoma | Causa real | Corrección |
|---------|-----------|------------|
| **En Windows el video exportado llevaba otra letra y cuadrados en vez de emojis, chino o árabe** (al editar se veía bien) | El proceso que exporta usaba `QT_QPA_PLATFORM=offscreen`, que en Windows solo conoce las letras propias de la app. En Linux y Mac sale idéntico (medido) | `worker.py` no lo pone en Windows; `test_exported_letters_are_the_ones_you_saw` compara el archivo exportado con la vista previa |
| En Windows ❤️ salía rayado y ⭐ sin color | Allí un emoji en color también tiene contorno, y se rellenaba como una letra | `compositor._in_color`: se mira el color, no el contorno |
| En Mac, un texto con emojis podía exportarse un poco corrido respecto a la vista previa | El ancho del emoji (1,00 o 1,08 de su tamaño) dependía de qué textos se habían dibujado antes en ese proceso | `fonts.load_fonts` fija «Apple Color Emoji» (medido en 8 casos: siempre 1,00) |
| Con DirectX 12 o NVIDIA, el botón «Usar mi tarjeta gráfica» salía sin texto | Nacía sin texto y `style.btn` le fijaba el tamaño de un botón de solo icono | Nace con «…»; `test_english` abre los ajustes con una gráfica simulada |
| Ventanas con el último renglón cortado | Qt no agranda una ventana ya abierta cuando un texto ocupa más líneas | `forms.Dialog.event` la hace crecer hasta lo que mide |
| A 1024 px (o con Windows agrandado) «Limpiar y cortar» quedaba tapado por la derecha | El panel de la prueba medía siempre 340 px | `Tool.resizeEvent` le da el 38 % del ancho, con tope de 340 |
| En Mac casi toda la app usaba la letra del sistema, y la lista de Herramientas y los títulos salían a 10 puntos | En macOS Qt trae una letra para cada tipo de control y `app.setFont` no la cambia. Las pruebas no lo veían: usan la ventana simulada | Primera regla `QWidget` en `style.apply`; `scripts/capturas.py` (ventana de verdad) falla si algún control lleva otra letra |
| **En Mac, la orden de instalar del README fallaba** (`VERSION?: unbound variable`), con la v5.0 ya publicada | El `sh` de macOS (bash 3.2) toma el «…» de `$VERSION…` como parte del nombre. Las pruebas instalaban un paquete local y se saltaban esa línea | `${VERSION}…`; `test_installer_downloads_and_rejects_a_bad_file` pasa por ese tramo con un `curl` de mentira |
| El primer arranque hablaba solo en español | Los avisos de los lanzadores estaban escritos fijos | `ClearCut.sh` y `preparar.ps1` miran el idioma del sistema |
| **Un error al dibujar cerraba la app de golpe** (violación de segmento) | El `QPainter` de un `paintEvent` que falla queda vivo y Qt no lo perdona | `style.painted`: el pincel se suelta siempre; el error se anota y la ventana sigue |
| Los títulos en árabe y persa salían con las palabras en orden inverso | Se dibujan palabra a palabra, de izquierda a derecha | `compositor._visual` las ordena como se leen |
| Un título largo en japonés o chino salía diminuto y en una sola línea | No llevan espacios: contaba como una palabra que no cabía, y entonces la letra se achica | `compositor._BREAK` dice dónde se puede partir |
| En griego, media palabra salía en un tipo de letra y media en otro | Montserrat y casi todas las incluidas traen π, Ω, μ… sueltas, y Qt busca el resto en otra | `compositor._family`: si falta alguna letra griega, el texto entero va en Inter |
| «Negrita» no hacía nada en árabe ni en hindi | Con las letras de un solo archivo se movía solo el eje de grosor, que la letra del sistema no tiene | Se pide además el peso cuando el texto lleva esas letras |
| Tampoco en japonés ni en chino, y en Mac en ninguna letra puesta por el sistema | Qt engorda la letra de reserva solo al pintar con ella, no en su contorno (`QPainterPath`), que es lo que dibuja la app | `compositor._with_bold` mide el contorno y, si no engorda, usa una letra del sistema que tenga negrita de verdad |
| En Windows, paneles más anchos que su hueco en italiano, filipino, griego, árabe y persa | Las letras del sistema son más anchas allí, y aquí todo cabía justo | `style._Scroll` parte en dos líneas el texto más largo; `Segment` reparte según la palabra. `test_languages.py` ensancha las letras (`CC_ANCHO`) para verlo en Linux |
| En hindi se perdían los signos de encima de las letras («कोई») | Qt elegía sola FreeSans, que declara menos altura de la que dibuja, y la etiqueta los cortaba | `style.LETTERS` dice qué letra preferir; `test_letters_are_whole` lo mide en los 14 idiomas |
| En árabe y persa, «1920 × 1080» se leía 1080 × 1920 | El «×» no tiene dirección y toma la del texto | La medida va entre U+2066 y U+2069 |
| Lo que añadía la IA podía dejar un final en negro (música de 60 s en un video de 15) | El recorte del final solo miraba lo que ya estaba en el proyecto | `plan._work` recorta también lo nuevo; solo alarga el video lo que se pone después de su final |
| Al cortar el borde de un clip con la IA se perdían su transición y sus fundidos; un subtítulo a un fotograma del corte se iba o se montaba con el siguiente | Se cortaba con `Project.split`, que los borra y no parte nada de menos de `MIN_DUR` | En los bordes, `plan._cut` usa `Project.trim`, como al arrastrar con el ratón |
| Cancelar mientras el llavero pedía la contraseña no evitaba el envío a la IA | Solo se miraba la cancelación al ir llegando la respuesta | `llm._call` la mira antes de enviar nada |
| En un título en árabe, la coma de «2025،» caía al otro lado | Cada palabra se dibuja suelta, y una cifra no sabe de qué lengua es la línea | `compositor._visual` le pone delante una marca invisible (U+200F o U+200E) |
| En el tema oscuro, una casilla sin marcar no se veía (lista de la IA, Ajustes, Apoyar) | Qt dibuja su borde con el color del fondo oscurecido: casi negro sobre negro | La casilla se dibuja con los colores del tema (`style.apply`, `assets/check-*.svg`) |
| En los menús de copiar y pegar salía inglés | Son textos de Qt, que trae sus propias traducciones y nadie cargaba | `style._speak` carga `qtbase_<idioma>` |

## Tras instalar la 5.1 en un PC de verdad (v5.1.1)

| Qué se veía | Causa | Qué se hizo |
|---|---|---|
| **Quien se encontraba la app en un idioma que no entiende no daba con el suyo**: «no está español» | La lista de Ajustes traducía los nombres: en indonesio ponía «Spanyol» | `Combo(names=True)`: cada idioma con su nombre propio; botón con un globo, siempre a la vista, abajo (`app._lang_menu`) |
| En un equipo con varios idiomas puestos en orden, se abría en inglés si ClearCut no habla el primero | Solo se miraba uno; en Windows, además, el español de Latinoamérica no está en la tabla de Python | `i18n.system_lang` recorre la lista (Linux y Mac) y en Windows compara sin el país. `probar_instalacion.py` lo mira en los tres sistemas |
| Abrir Ajustes y cerrarlos dejaba fijado el nivel de potencia | Se guardaba lo que solo se estaba proponiendo | Se guarda solo lo que se cambia |
| Las opciones con número (720p, 4K, imágenes por segundo) avisaban de su cambio con un valor vacío | `Signal(str)` no convierte un número | `Combo.picked` y `Segment.picked` son `Signal(object)` |
| Ctrl+clic en el único clip elegido y mover el ratón: error interno | Ese clic lo suelta, y ya no quedaba nada que arrastrar | `timeline.mousePressEvent` no empieza el arrastre |
| La memoria subía con cada ventana que se abría y cerraba (15 veces Ajustes: 34 MB) | Una ventana de Qt cerrada sigue viva mientras lo esté su madre | `forms.Dialog.exec` la suelta al cerrarse. Lo que se lea de ella, justo después, sin esperar |
| En 10 idiomas, «No se pudo abrir:» salía pegado al nombre del archivo | A la traducción le faltaba el espacio del final | `i18n_check.py` compara los espacios de las puntas (`pegadas`) |
| En árabe y persa se cortaba la última letra de algunos renglones | Qt corre cada renglón el ancho del espacio donde lo parte | `style.label` deja 8 px a la izquierda al escribir de derecha a izquierda |

La memoria también sube unos 40 MB al cortar y deshacer muchas veces, pero no es una fuga: se estabiliza, y con `malloc_trim` vuelve a su sitio.

Límite conocido: un proyecto de más de 50.000 clips se guarda pero no se vuelve a abrir (`model.MAX_CLIPS`, protección contra
archivos hechos a mala idea). Una hora de charla sin silencios son unos 5.000.
