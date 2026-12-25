<div align="center">

### [🇬🇧 English](README.md) &nbsp;·&nbsp; 🇪🇸 Español

<img src="AutoSuite/assets/icon.png" width="110" alt="Logo de ClearCut">

# ClearCut

### Edita tus videos, limpia tu voz y corta los silencios. Una sola app, gratis.

Editor de video · Limpieza de voz · Quitar silencios · Subtítulos · Música a medida · Videos verticales

Hecho por **Qhero** · [qhero.net](https://qhero.net) · [Licencia y créditos](#-privacidad-licencia-y-créditos)

[![Descargar](https://img.shields.io/github/v/release/qhero256/clearcut?label=descargar&color=2bd4d9)](https://github.com/qhero256/clearcut/releases/latest)
[![Pruebas](https://github.com/qhero256/clearcut/actions/workflows/pruebas.yml/badge.svg?branch=main)](https://github.com/qhero256/clearcut/actions/workflows/pruebas.yml)
[![Licencia: MIT](https://img.shields.io/badge/licencia-MIT-2ed573.svg)](LICENSE)
![Windows · macOS · Linux](https://img.shields.io/badge/Windows%20·%20macOS%20·%20Linux-f5a524.svg)

**[⚡ Instalarlo](#-instalar-clearcut) · [🎬 Tu primer video](#-tu-primer-video) · [🧹 Quitarlo](#-quitarlo-como-si-nunca-hubiera-estado) · [💛 Apoyar](https://qhero.net/donaciones/)**

<img src="docs/img/editor-es.jpg" width="900" alt="El editor de ClearCut: biblioteca, vista previa, propiedades y línea de tiempo">

</div>

---

## 🤔 ¿Qué es ClearCut?

Un editor de video para quien quiere **publicar**, no estudiar un manual:

1. Suelta tus clips en la ventana.
2. Pulsa un botón para quitar los silencios y otro para limpiar la voz.
3. Pon un título y una canción, y exporta.

Todo se hace **en tu equipo**: sin cuenta, sin marca de agua, sin límite de tiempo y sin subir nada. Si *tú quieres*
[conectar una IA](#-edita-con-la-ia-que-ya-usas), recibe una descripción escrita del proyecto, nunca el video.

🌍 En 14 idiomas: español, inglés, portugués, francés, italiano, indonesio, filipino, turco, griego, japonés, chino, hindi, árabe y persa. Se abre en el de tu equipo y se cambia con el botón 🌐 de abajo.

## ⚡ Instalar ClearCut

Tarda unos minutos y funciona igual en los tres sistemas: va en **tu carpeta de usuario**, no pide la contraseña de
administrador y no toca el Python que ya tengas.

### Opción 1: con una orden

<table>
<tr><th>🪟 Windows</th><td>

Clic derecho en el botón **Inicio** › **Terminal** (o **Windows PowerShell**), pega esto y pulsa <kbd>Intro</kbd>:

```powershell
irm https://raw.githubusercontent.com/qhero256/clearcut/main/install.ps1 | iex
```

</td></tr>
<tr><th>🍎 macOS</th><td>

Abre **Terminal** (<kbd>Cmd</kbd>+<kbd>Espacio</kbd> y escribe *Terminal*), pega esto y pulsa <kbd>Intro</kbd>:

```bash
curl -fsSL https://raw.githubusercontent.com/qhero256/clearcut/main/install.sh | sh
```

</td></tr>
<tr><th>🐧 Linux</th><td>

Abre una terminal (<kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>T</kbd>), pega esto con <kbd>Ctrl</kbd>+<kbd>Mayús</kbd>+<kbd>V</kbd>
y pulsa <kbd>Intro</kbd>:

```bash
curl -fsSL https://raw.githubusercontent.com/qhero256/clearcut/main/install.sh | sh
```

</td></tr>
</table>

Al terminar, ClearCut se abre solo y queda en tu menú de aplicaciones. 🎉
**Para ponerlo al día**, repite la misma línea: tus ajustes y proyectos se conservan.

> [!TIP]
> ¿Prefieres leer un guion antes de ejecutarlo? Aquí están: [install.sh](install.sh) · [install.ps1](install.ps1). Descargan esta
> versión por HTTPS y comprueban su suma SHA-256 antes de usarla.

### Opción 2: descargarlo

1. **[⬇ Descargar ClearCut 5.1.1 (ZIP)](https://github.com/qhero256/clearcut/releases/download/v5.1.1/ClearCut-5.1.1.zip)** y descomprímelo donde lo quieras tener.
2. Abre el archivo de tu sistema:

| Sistema | Abre | Si protesta la primera vez |
|---|---|---|
| 🪟 **Windows** | `ClearCut.bat` | «Windows protegió su PC»: **Más información › Ejecutar de todas formas** |
| 🍎 **macOS** | `ClearCut.command` | Ajustes del Sistema › Privacidad y seguridad › **Abrir igualmente** |
| 🐧 **Linux** | `ClearCut.sh` | Si se abre como texto: clic derecho › **Ejecutar como programa**, o `bash ClearCut.sh` en una terminal |

> [!NOTE]
> Esos avisos salen porque ClearCut no va firmado con un certificado de pago. Con la orden de la opción 1 no aparecen.

<details><summary><b>¿Qué necesita mi equipo?</b></summary>

| | Mínimo | Cómodo |
|---|---|---|
| Sistema | Windows 10 u 11 (64 bits), macOS 14 o posterior, Linux de 2022 en adelante (Ubuntu 22.04, Mint 21, Debian 12, Fedora 35…) | |
| Procesador | 2 núcleos | 4 núcleos o más |
| Memoria | 4 GB | 8 GB (16 GB para los módulos de IA) |
| Disco | 1,5 GB | más tus videos, y hasta 5 GB si instalas todos los módulos de IA |

Solo hace falta internet la primera vez (unos 300 MB) y para descargar los módulos de IA. En un equipo modesto elige **Ligero** en
Ajustes: la vista previa pierde nitidez, pero el video final sale igual de bien.

</details>

## 🎬 Tu primer video

1. **Video nuevo**, y arrastra tus clips a la ventana. Se ponen uno tras otro.
2. Elige un clip y pulsa **Ayudantes › Quitar silencios** y luego **Limpiar la voz**.
3. Pon un título desde **Texto** y una canción desde **Audio**. **Bajar la música al hablar** hace la mezcla.
4. **Exportar** (<kbd>Ctrl</kbd>+<kbd>E</kbd>).

## ✨ Qué hace

| | |
|---|---|
| ✂️ **Editar** | Las pistas que necesites, imán, dividir, recortar, velocidad, marcha atrás, marcas y deshacer. Graba tu voz mientras ves el video |
| 🎞️ **Animar** | 44 transiciones, 24 animaciones de entrada y salida, 11 en bucle, y fotogramas clave de posición, tamaño, giro, opacidad y volumen |
| 🎨 **Decorar** | 21 filtros de color, 13 efectos, pantalla verde, modos de fusión, recorte y fondo difuminado |
| 🔤 **Explicar** | 19 estilos de texto, flechas, globos, difuminar o pixelar una zona, foco, lupa y 12 efectos de sonido |
| 💬 **Subtitular** | Escríbelos, o abre un archivo `.srt` o `.vtt`. Al exportar se guardan también como `.srt` |
| 🪄 **Ayudantes** | Un clic sobre un clip: quitar silencios · limpiar la voz · bajar la música al hablar · ajustar la música al video · versión vertical · congelar el instante |
| 📤 **Exportar** | MP4 (H.264, HEVC, AV1), WebM, MOV ProRes, GIF, MP3 o WAV |

### 🧰 Herramientas rápidas, sin abrir el editor

<img src="docs/img/herramientas-es.jpg" width="900" alt="La página Herramientas: limpiar y cortar, subtítulos, separar pistas, duración de la música, video en bucle, resolución y tamaño de fotos">

### 💬 Edita con la IA que ya usas

Conecta **ChatGPT, Claude, Gemini, Perplexity, Kimi, Qwen, DeepSeek, Grok, Mistral** o cualquier otra de las 20 de la lista, y pide con tus
palabras: *«quita lo que repito, pon un título al empezar y acerca la imagen en lo importante»*.

<img src="docs/img/ia-es.jpg" width="560" alt="Editar con IA: una petición con palabras y la lista de cambios que propone, cada uno con su casilla">

- **Decides tú.** Ves la lista de cambios antes de que se haga ninguno, desmarcas lo que no te guste y un solo
  <kbd>Ctrl</kbd>+<kbd>Z</kbd> los deshace todos.
- **Sabes lo que se envía:** nombres, tiempos, ajustes y textos del proyecto. Unas pocas imágenes pequeñas, solo si lo activas. Nunca
  el video ni el sonido.
- **Tu clave es tuya:** se guarda en el llavero de tu sistema y solo viaja al servicio que elegiste.
- **¿Sin clave?** Copia la petición, pégala en la página de cualquier IA y trae su respuesta. O usa **Ollama** o **LM Studio**, que corren
  en tu propio equipo, gratis y sin internet.

Está en **Ayudantes › Editar con IA**. La clave se crea en la web de cada IA, y lo que uses te lo cobra esa empresa (algunas dan una parte
gratis). Una suscripción de chat, como ChatGPT Plus, normalmente no la incluye.

### 🧠 Módulos de IA, solo si los quieres

Para equipos que puedan con ellos: subtítulos automáticos, quitar el fondo sin pantalla verde, separar voz y música, y mejorar la
resolución. Cada uno se descarga solo cuando lo pides, después funciona sin internet y usa la tarjeta gráfica si puede. Vienen
apagados.

<details><summary><b>⌨️ Teclas rápidas</b></summary>

| Acción | Tecla |
|---|---|
| Reproducir o parar | Espacio |
| Dividir por el cursor | S |
| Quitar lo de la izquierda / derecha del cursor | Q / W |
| Borrar | Supr |
| Deshacer · Rehacer | Ctrl+Z · Ctrl+Y |
| Copiar · Cortar · Pegar · Duplicar | Ctrl+C · Ctrl+X · Ctrl+V · Ctrl+D |
| Un fotograma / un segundo | ← → / Mayús+← → |
| Corte anterior · siguiente | ↑ · ↓ |
| Marca · Ver todo el proyecto | M · 0 |
| Guardar · Exportar · Ayuda | Ctrl+S · Ctrl+E · F1 |

En un Mac, usa <kbd>Cmd</kbd> en lugar de Ctrl.

</details>

## 🧹 Quitarlo, como si nunca hubiera estado

**Desde la app:** Ajustes › **Desinstalar ClearCut…**

**O con una orden**, aunque la app ya no abra:

| Sistema | Orden |
|---|---|
| 🪟 **Windows** | `irm https://raw.githubusercontent.com/qhero256/clearcut/main/uninstall.ps1 \| iex` |
| 🍎 **macOS** y 🐧 **Linux** | `curl -fsSL https://raw.githubusercontent.com/qhero256/clearcut/main/uninstall.sh \| sh` |

Quita el programa, su propio Python, los módulos de IA, los ajustes, los temporales y el acceso del menú. **Tus videos y proyectos
no se tocan nunca**, y si tenías uno sin guardar, te lo deja en tu carpeta de usuario. Si descargaste el ZIP, borra también esa
carpeta.

## 🆘 Si algo va mal

| Qué pasa | Qué hacer |
|---|---|
| «No se pudo descargar» al instalar | Revisa la conexión y repítelo: sigue donde se quedó |
| No abre en Linux | Abre una terminal en su carpeta y escribe `bash ClearCut.sh`: dice qué falta |
| La vista previa va a tirones | Ajustes › **Ligero**. El video exportado no cambia |
| Se cortan las primeras palabras tras una pausa | En **Quitar silencios**, sube el «Aire que deja al cortar» |
| Un clip dice «No se encuentra» | El archivo se movió o cambió de nombre: clic derecho en la biblioteca y cámbialo |
| Se cerró de golpe | Ábrelo otra vez: ofrece recuperar el proyecto (se guarda solo cada pocos segundos) |

¿Otra cosa? Pulsa **Reportar un error**, abajo en la ventana, o [escríbenos aquí](https://qhero.net/contactanos/). Si es un problema de seguridad, mira
[SECURITY.es.md](SECURITY.es.md).

> [!NOTE]
> Cada versión se instala, se abre, se prueba y se quita de forma automática en Windows, macOS y Linux antes de publicarse. El uso
> diario por una persona, de momento, solo ha sido en Linux: si ves algo raro en Windows o macOS, cuéntalo.

## 🔒 Privacidad, licencia y créditos

- **Privacidad:** sin cuentas, sin estadísticas, sin telemetría. Solo se conecta para descargar lo que pides y, si
  conectas una IA, para hablar con ese servicio cuando pulsas el botón.
- **Licencia:** [MIT](LICENSE) © 2026 [Qhero](https://qhero.net). Puedes usarlo en trabajos pagados; lo que hagas con él es tuyo.
- **Hecho con** Qt, FFmpeg, PyAV, DeepFilterNet y otros proyectos libres: la lista completa, con sus licencias, está en
  [TERCEROS.md](TERCEROS.md).
- Se ofrece «tal cual», sin garantía. Usa solo material sobre el que tengas derechos. Windows, macOS, YouTube y los demás nombres
  son de sus dueños, que no tienen relación con ClearCut.

<div align="center">

### 💛 ¿ClearCut te ahorra tiempo? [Puedes apoyarlo aquí](https://qhero.net/donaciones/)

<sub>**Para desarrollar:** [Mapa](docs/MAP.md) · [Arquitectura](docs/ARCHITECTURE.md) · [Reglas](docs/REGLAS.md) ·
[Cambios](docs/CHANGELOG.md) · [Seguridad](docs/SEGURIDAD.md) · pruebas: `bash scripts/probar.sh`</sub>

</div>
