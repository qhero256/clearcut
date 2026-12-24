# Historial de cambios

## v5.0 — 2026-12-22

**ClearCut pasa a ser un editor de video completo.** Interfaz nueva hecha con Qt 6 (`studio/`); la de CustomTkinter se retira.

**Editor**
- Línea de tiempo con varias pistas, imán, dividir, recortar, mover varios a la vez, velocidad, marcha atrás, marcas y
  deshacer sin límite práctico. Vista previa en tiempo real, con sonido.
- 44 transiciones, 24 animaciones de entrada y salida, 11 en bucle, fotogramas clave, 21 filtros, 13 efectos, pantalla verde,
  19 estilos de texto, 14 formas y zonas (pixelar, difuminar, foco, lupa) y 12 efectos de sonido propios.
- Ayudantes: quitar silencios, limpiar la voz, bajar la música al hablar, ajustar la música al video, versión vertical,
  congelar imagen, subtítulos (automáticos, a mano o de un archivo .srt o .vtt), quitar el fondo, separar voz y música.
- Grabar la voz viendo el video. Exportar a MP4 (H.264, HEVC, AV1), WebM, ProRes, GIF, MP3 y WAV. Autoguardado y recuperación.

**Herramientas sueltas**: limpiar y cortar, subtítulos para YouTube, separar voz y música, alargar o acortar música, video en
bucle, mejorar resolución y tamaño de fotos.

**Motores corregidos**
- Quitar silencios ya no separa la imagen de la voz: antes se iban hasta 1,5 s en un video con 200 cortes, y mucho más si el
  video venía de una grabación de pantalla con ritmo variable.
- Los videos de móvil grabados en vertical ya no salen tumbados. WebM, WMV y FLV funcionan en todos los modos.
- El sonido que empieza un poco después que la imagen (OBS, móviles) queda en su sitio.
- PicCut ya no puede escribir encima de las fotos originales; las de 16 bits y las de imprenta (CMYK) conservan sus colores.
- Dos trabajos sobre el mismo archivo ya no se pisan.

**Módulos potentes (opcionales)**: subtítulos con Whisper, quitar el fondo, separar voz y música y ampliar, con tarjeta gráfica
si la hay. Tres niveles de rendimiento.

**Instalación**: un doble clic prepara su propio Python, sin permisos de administrador. De varios GB a unos 700 MB. Fuera torch,
librosa, numba y auto-editor; todo lo que se descarga va comprobado con SHA-256.

**Lo demás**: español e inglés en toda la app, tema claro y oscuro, ventana de apoyo con «no mostrar más» (vuelve al mes),
«Acerca de» con autoría, licencia (MIT), aviso legal, privacidad y componentes de otros. Pruebas automáticas en `tests/`.

## v4.20 a v4.45 — de julio de 2026 (no se publicaron)

La misma app con otra interfaz (CustomTkinter), usada solo por el autor. De ahí vienen los motores de la v5.0: limpieza de voz,
corte de silencios propio, control de respiros, reducción de ruido sin IA, bucles de música, separación de pistas y fotos. Los
fallos de esa época y su causa están en [BUGS.md](BUGS.md).

## v3.40 — 2026-01-03

Primera versión pública: un cuaderno de Jupyter que limpiaba la voz y cortaba los silencios de un video. Sigue en
[`Legacy/`](../Legacy).
