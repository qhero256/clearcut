# Mapa del proyecto

<!-- GENERADO por tools/docmap.py — no editar a mano. -->

88 archivos · 24401 líneas de código.

Para saber dónde tocar algo sin leerse el repo entero.

## Arranque

| Archivo | Líneas | Qué hace |
|---------|-------:|----------|
| `AutoSuite/main.py` | 51 | ClearCut — punto de entrada. Una app de Qhero (https://qhero.net) |
| `ClearCut.sh` | 112 | ClearCut · una app de Qhero (https://qhero.net) |
| `ClearCut.bat` | 31 | ClearCut - una app de Qhero (https://qhero.net) |
| `ClearCut.command` | 4 | ClearCut · una app de Qhero (https://qhero.net) |

## Interfaz y editor (studio/)

| Archivo | Líneas | Qué hace |
|---------|-------:|----------|
| `AutoSuite/studio/app.py` | 874 | La ventana de ClearCut: inicio, editor y herramientas, y lo que los une |
| `AutoSuite/studio/assistant.py` | 520 | Editar con IA: la ventana donde se conecta un servicio y la ventana donde se le pide |
| `AutoSuite/studio/audio.py` | 228 | Mezcla de sonido del proyecto. La misma para escuchar y para exportar |
| `AutoSuite/studio/compositor.py` | 627 | Une las pistas en una imagen. La MISMA función pinta la vista previa y el video |
| `AutoSuite/studio/dialogs.py` | 524 | Ventanas de la app: exportar, apoyar, acerca de, ajustes, ayuda y desinstalar |
| `AutoSuite/studio/doc.py` | 594 | El proyecto abierto y todo lo que se puede hacer con él |
| `AutoSuite/studio/fonts.py` | 35 | Tipos de letra que vienen con la app (libres, OFL): iguales en Windows, Linux y macOS |
| `AutoSuite/studio/forms.py` | 398 | Formularios y ventanas: se describen con una lista de campos y salen solos |
| `AutoSuite/studio/fx.py` | 507 | Animaciones y transiciones: el catálogo y cómo se dibuja cada una |
| `AutoSuite/studio/home.py` | 113 | La pantalla de inicio: empezar un video, usar una herramienta suelta o seguir un proyecto |
| `AutoSuite/studio/inspector.py` | 612 | Panel de propiedades: lo que se puede cambiar del clip elegido |
| `AutoSuite/studio/jobs.py` | 263 | Cola de trabajos largos: uno a la vez, cada uno en su propio proceso |
| `AutoSuite/studio/library.py` | 504 | La biblioteca: todo lo que se puede poner en el proyecto, a un clic o arrastrando |
| `AutoSuite/studio/looks.py` | 151 | Color de los clips. Todos los ajustes y filtros se juntan en UNA tabla 3D (LUT), |
| `AutoSuite/studio/media.py` | 606 | Lectura de medios: fotogramas ya escalados y coloreados, miniaturas y ondas |
| `AutoSuite/studio/model.py` | 798 | El proyecto del editor: pistas, clips, fotogramas clave y deshacer |
| `AutoSuite/studio/plan.py` | 859 | Editar con IA: qué se le cuenta del proyecto, qué puede pedir y cómo se hace |
| `AutoSuite/studio/player.py` | 325 | Reproductor de la vista previa: un hilo mezcla el sonido y manda el reloj; otro |
| `AutoSuite/studio/presets.py` | 164 | Lo que viene hecho: plantillas de texto y efectos de sonido |
| `AutoSuite/studio/record.py` | 206 | Grabar la voz mientras se ve el video |
| `AutoSuite/studio/render.py` | 461 | Exportar el proyecto. Corre en un proceso aparte (`studio/worker.py`): la |
| `AutoSuite/studio/stage.py` | 539 | El visor: enseña el fotograma y deja mover, agrandar y girar lo elegido con el |
| `AutoSuite/studio/style.py` | 967 | Aspecto de toda la app: colores, iconos y los controles que se repiten |
| `AutoSuite/studio/tasks.py` | 520 | Los ayudantes: trabajos que se hacen solos sobre los clips del proyecto |
| `AutoSuite/studio/timeline.py` | 867 | La línea de tiempo. Un solo widget que lo dibuja todo: mover un clip o |
| `AutoSuite/studio/tools.py` | 646 | Herramientas: lo que ClearCut ya sabía hacer, sin abrir el editor |
| `AutoSuite/studio/worker.py` | 223 | Lo que tarda, en un proceso aparte: `main.py --trabajo encargo.json` |

## Motores (modules/)

| Archivo | Líneas | Qué hace |
|---------|-------:|----------|
| `AutoSuite/modules/clearcut/breath.py` | 240 | Quita-respiraciones (breath control) — 100% offline, sin IA pesada |
| `AutoSuite/modules/clearcut/config.py` | 181 | Ajustes de ClearCut y sus presets. Los valores por defecto SON el preset |
| `AutoSuite/modules/clearcut/cutter.py` | 286 | Corte de silencios propio: detecta dónde hablas y corta con UN pase de ffmpeg |
| `AutoSuite/modules/clearcut/denoise.py` | 86 | Limpieza de voz con IA (DeepFilterNet 3) mediante el programa oficial |
| `AutoSuite/modules/clearcut/engine.py` | 622 | Motor de ClearCut: limpieza con IA, masterización y corte de silencios |
| `AutoSuite/modules/clearcut/reafir.py` | 167 | ReaFIR — reducción de ruido por sustracción espectral, SIN el sonido robótico |
| `AutoSuite/modules/clearcut/splitter.py` | 129 | Splitter — parte el archivo exportado en trozos de N minutos |
| `AutoSuite/modules/llm.py` | 304 | Hablar con la IA que elija la persona: ChatGPT, Claude, Gemini… o una que corre en su propio equipo |
| `AutoSuite/modules/loopy/engine.py` | 138 | Loop de video: repite un clip corto hasta la duración pedida, sin saltos |
| `AutoSuite/modules/mixcut/config.py` | 39 | Ajustes de MixCut: separar, quitar o reemplazar las pistas de un video |
| `AutoSuite/modules/mixcut/engine.py` | 148 | MixCut — separar y reemplazar pistas de video/audio |
| `AutoSuite/modules/piccut/config.py` | 46 | Ajustes de PicCut: tamaño, modo de encuadre y calidad del lote de imágenes |
| `AutoSuite/modules/piccut/engine.py` | 335 | PicCut engine — batch image resize + center-crop (Paint.NET style) |
| `AutoSuite/modules/pipeline.py` | 361 | Pipeline — combina el motor de ClearCut (sonido) con el de MixCut (pistas) |
| `AutoSuite/modules/power/__init__.py` | 201 | Módulos potentes: IA opcional para quien tenga equipo |
| `AutoSuite/modules/power/matte.py` | 140 | Quitar el fondo sin pantalla verde |
| `AutoSuite/modules/power/stems.py` | 82 | Separar la voz de la música con HT-Demucs (sin torch) |
| `AutoSuite/modules/power/subs.py` | 112 | Subtítulos automáticos con Whisper (faster-whisper): el sonido no sale del equipo |
| `AutoSuite/modules/power/upscale.py` | 108 | Mejorar la resolución de fotos y videos (Real-ESRGAN, modelo ligero) |
| `AutoSuite/modules/pythocut/config.py` | 25 | Ajustes de PythoCut: duración objetivo y fundidos del loop |
| `AutoSuite/modules/pythocut/engine.py` | 166 | PythoCut: alargar o acortar música hasta una duración exacta |
| `AutoSuite/modules/pythocut/remix.py` | 217 | Alargar o acortar música sin que se note: busca dos pulsos de la canción que |

## Núcleo (core/)

| Archivo | Líneas | Qué hace |
|---------|-------:|----------|
| `AutoSuite/core/about.py` | 39 | Quién hace ClearCut, con qué licencia y con qué piezas de otros. Lo enseña «Acerca de» |
| `AutoSuite/core/components.py` | 168 | Piezas que se descargan aparte: la voz con IA y los módulos potentes |
| `AutoSuite/core/donations.py` | 46 | Donaciones a Qhero: los datos y cuándo se enseña la ventana |
| `AutoSuite/core/i18n.py` | 124 | Los idiomas de ClearCut |
| `AutoSuite/core/paths.py` | 93 | Carpetas de ClearCut en cada sistema y puesta a punto del PATH |
| `AutoSuite/core/performance.py` | 84 | Qué puede con este equipo: núcleos, memoria y tarjeta gráfica, y el nivel elegido |
| `AutoSuite/core/screen.py` | 56 | Lo que Qt necesita del sistema para abrir ventanas en Linux |
| `AutoSuite/core/settings.py` | 83 | Ajustes que se recuerdan entre sesiones (idioma, avisos ya vistos...) |
| `AutoSuite/core/setup.py` | 276 | Primer arranque: deja listo el entorno propio y relanza la app con él |
| `AutoSuite/core/shortcut.py` | 111 | Acceso directo de ClearCut en el menú de aplicaciones de cada sistema |
| `AutoSuite/core/uninstall.py` | 85 | Quitar de este equipo todo lo que ClearCut instaló, descargó o guardó |
| `AutoSuite/core/utils.py` | 212 | Utilidades compartidas: tipo de archivo, metadatos, calidad de exportación y |
| `AutoSuite/core/vault.py` | 63 | Las claves de los servicios de IA, donde cada sistema guarda sus contraseñas: Administrador de |
| `AutoSuite/core/preparar.ps1` | 64 | Descarga uv (comprobando su suma) y con él un Python propio en la carpeta de |

## Pruebas (tests/)

| Archivo | Líneas | Qué hace |
|---------|-------:|----------|
| `tests/base.py` | 158 | Lo común de las pruebas: ajustes y datos en una carpeta temporal, sin ventanas en pantalla, y medios de muestra |
| `tests/test_ai.py` | 798 | Editar con IA: hablar con los servicios (contra uno de mentira), guardar las claves, y aplicar lo que propone |
| `tests/test_core.py` | 412 | Ajustes, donaciones, descargas, versiones, desinstalar y trabajos en segundo plano.  python tests/test_core.py |
| `tests/test_engines.py` | 250 | Los motores de siempre, uno por uno y con medios de muestra.  python tests/test_engines.py |
| `tests/test_languages.py` | 256 | Abre la app entera en otro idioma: nada en español en pantalla y ningún texto cortado |
| `tests/test_legal.py` | 131 | Todo lo que ClearCut usa de otros está acreditado con su licencia.  python tests/test_legal.py |
| `tests/test_model.py` | 118 | Reglas de edición del proyecto. Todas las pruebas: scripts/probar.sh |
| `tests/test_monkey.py` | 285 | Un mono con ratón y teclado: pulsa, arrastra, escribe y elige al azar por toda la app, y ningún fallo interno se calla |
| `tests/test_render.py` | 389 | Lo exportado es fiel: color, sincronía entre imagen y sonido, giro del móvil y recorte del fondo.  python tests/test_render.py |
| `tests/test_tasks.py` | 520 | Los asistentes del editor, de punta a punta: ventana, proceso aparte y resultado.  python tests/test_tasks.py |
| `tests/test_timeline.py` | 299 | Línea de tiempo y documento: el ratón hace lo que se espera y todo se deshace.  python tests/test_timeline.py |
| `tests/test_tools.py` | 170 | Las herramientas de la página «Herramientas»: prueba corta, proceso entero y resultado.  python tests/test_tools.py |
| `tests/test_window.py` | 780 | La ventana entera usada como la usa una persona: atajos, menús, guardar, exportar, tema.  python tests/test_window.py |

## Herramientas (tools/ y scripts/)

| Archivo | Líneas | Qué hace |
|---------|-------:|----------|
| `tools/docmap.py` | 121 | Genera `docs/MAP.md`: el mapa de «qué archivo hace qué» |
| `tools/i18n_check.py` | 160 | Comprobador de traducción.  Uso:  python tools/i18n_check.py [--list] [--sobran] |
| `scripts/capturas.py` | 140 | Rehace las capturas del README (docs/img/) con la app de verdad:  <python de ClearCut> scripts/capturas.py es|en |
| `scripts/fijar_versiones.py` | 45 | Rehace AutoSuite/requirements/*.txt (versiones y sumas SHA-256) a partir de los .in |
| `scripts/probar_instalacion.py` | 256 | Instala ClearCut con la orden del README en una carpeta personal de mentira, lo usa, lo quita y mira que no quede NADA |
| `scripts/revisar_dependencias.py` | 57 | ¿Algún paquete de ClearCut tiene un fallo de seguridad conocido? Pregunta a OSV (osv.dev) |
| `scripts/probar.sh` | 35 | Pasa todas las pruebas con el Python de ClearCut, de dos en dos y con prioridad baja |
| `scripts/actualizar-herramientas.sh` | 55 | Pone al día las herramientas de desarrollo de la carpeta `repo/` (pedido del dueño, 2026-11-12: |
