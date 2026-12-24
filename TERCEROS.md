# Componentes de otros · Third-party notices

**ClearCut** es de **Qhero** ([qhero.net](https://qhero.net)) y se publica con licencia [MIT](LICENSE). Esa licencia cubre solo
el código de ClearCut. Cada componente de esta lista es de sus autores y conserva su propia licencia.

*ClearCut is made by Qhero (qhero.net) and released under the MIT license, which covers ClearCut's own code only. Every
component below belongs to its authors and keeps its own license.*

## Incluidos en ClearCut · Shipped with ClearCut

| Componente | Licencia | Origen |
|---|---|---|
| 14 archivos de letra: Anton, Archivo Black, Bangers, Bebas Neue, Caveat, Inter, Montserrat, Oswald, Pacifico, Playfair Display, Poppins (2), Press Start 2P, Righteous | SIL Open Font License 1.1 ([texto y autores](AutoSuite/assets/fonts/LICENSE-OFL.txt)) | [google/fonts](https://github.com/google/fonts) |
| libxcb-cursor (xcb-util-cursor 0.1.4), solo Linux, sin cambios | MIT/X ([texto](AutoSuite/assets/linux/LICENCIA-xcb-util-cursor.txt)) | [xcb.freedesktop.org](https://xcb.freedesktop.org) |

## Se descargan al preparar el programa · Downloaded on first start

ClearCut no los reparte: el lanzador los baja de su sitio oficial (PyPI, GitHub) y comprueba cada archivo.
*ClearCut does not redistribute them; the launcher downloads them from their official source and verifies every file.*

| Componente | Licencia | Página |
|---|---|---|
| uv | MIT o Apache-2.0 | https://github.com/astral-sh/uv |
| Python (python-build-standalone) | PSF-2.0; las recetas, MPL-2.0 | https://github.com/astral-sh/python-build-standalone |
| pyside6-essentials, shiboken6 (Qt 6) | LGPL-3.0 (es la que usa ClearCut), GPL-2.0 o GPL-3.0 | https://pyside.org |
| av (PyAV) | BSD-3-Clause | https://github.com/PyAV-Org/PyAV |
| FFmpeg, x264, x265 y demás códecs dentro de av e imageio-ffmpeg | LGPL-2.1 o posterior y GPL-2.0 o posterior | https://ffmpeg.org/legal.html |
| imageio-ffmpeg | BSD-2-Clause | https://github.com/imageio/imageio-ffmpeg |
| numpy | BSD-3-Clause y otras permisivas | https://numpy.org |
| pillow | MIT-CMU | https://python-pillow.github.io |
| soundfile | BSD-3-Clause; lleva libsndfile, LGPL-2.1 | https://github.com/bastibe/python-soundfile |
| sounddevice | MIT; lleva PortAudio, MIT | https://github.com/spatialaudio/python-sounddevice |
| cffi | MIT-0 | https://cffi.readthedocs.io |
| pycparser | BSD-3-Clause | https://github.com/eliben/pycparser |
| typing-extensions | PSF-2.0 | https://github.com/python/typing_extensions |
| certifi | MPL-2.0 | https://github.com/certifi/python-certifi |
| keyring, jaraco-classes, jaraco-context, jaraco-functools | MIT | https://github.com/jaraco/keyring |
| more-itertools | MIT | https://github.com/more-itertools/more-itertools |
| cryptography (solo Linux) | Apache-2.0 o BSD-3-Clause; lleva OpenSSL, Apache-2.0 | https://cryptography.io |
| secretstorage (solo Linux) | BSD-3-Clause | https://github.com/mitya57/secretstorage |
| jeepney (solo Linux) | MIT | https://gitlab.com/takluyver/jeepney |
| pywin32-ctypes (solo Windows) | BSD-3-Clause | https://github.com/enthought/pywin32-ctypes |
| DeepFilterNet 3 (`deep-filter`) | MIT o Apache-2.0 | https://github.com/Rikorose/DeepFilterNet |

## Módulos potentes, solo si se piden · AI modules, only on request

| Componente | Licencia | Página |
|---|---|---|
| onnxruntime, onnxruntime-gpu | MIT | https://onnxruntime.ai |
| onnxruntime-directml (Windows) | MIT; lleva DirectML, con licencia de Microsoft | https://github.com/microsoft/DirectML |
| nvidia-cublas-cu12, nvidia-cudnn-cu12, nvidia-cufft-cu12, nvidia-curand-cu12, nvidia-cuda-runtime-cu12, nvidia-cuda-nvrtc-cu12, nvidia-nvjitlink-cu12 | Licencia de NVIDIA (no es software libre) | https://docs.nvidia.com/cuda/eula/ |
| faster-whisper | MIT | https://github.com/SYSTRAN/faster-whisper |
| ctranslate2 | MIT | https://github.com/OpenNMT/CTranslate2 |
| tokenizers, huggingface-hub, hf-xet | Apache-2.0 | https://github.com/huggingface |
| flatbuffers | Apache-2.0 | https://google.github.io/flatbuffers/ |
| protobuf | BSD-3-Clause | https://protobuf.dev |
| sympy, mpmath | BSD-3-Clause | https://www.sympy.org |
| packaging | Apache-2.0 o BSD-2-Clause | https://github.com/pypa/packaging |
| coloredlogs, humanfriendly | MIT | https://github.com/xolox/python-coloredlogs |
| anyio, h11, filelock, truststore, pyyaml | MIT | https://pypi.org |
| click, colorama, fsspec, idna, httpx2, httpcore2 | BSD-3-Clause | https://pypi.org |
| tqdm | MPL-2.0 y MIT | https://github.com/tqdm/tqdm |

### Modelos de IA · AI models

| Modelo | Para qué | Licencia | De dónde se baja |
|---|---|---|---|
| Whisper (OpenAI) | Subtítulos | MIT | Systran/faster-whisper-tiny, Systran/faster-whisper-base, Systran/faster-whisper-small, mobiuslabsgmbh/faster-whisper-large-v3-turbo |
| MediaPipe Selfie Segmentation (Google) | Quitar el fondo | Apache-2.0 | onnx-community/mediapipe_selfie_segmentation |
| MODNet (ZHKKKe) | Quitar el fondo | Apache-2.0 | Xenova/modnet |
| BiRefNet (ZhengPeng7) | Quitar el fondo | MIT | onnx-community/BiRefNet_lite-ONNX |
| Demucs (Meta) | Separar voz y música | MIT | StemSplitio/htdemucs-ft-vocals-onnx |
| Real-ESRGAN (Xintao Wang) | Ampliar | BSD-3-Clause | CoderViking/realesr-general-x4v3-onnx |

## Qt y la LGPL

ClearCut usa Qt 6 y PySide6 sin modificar, con licencia LGPL-3.0. Se instalan aparte, en la carpeta de datos de ClearCut, y
puedes cambiarlos por tu propia versión compatible. Código fuente: https://download.qt.io/official_releases/QtForPython/

*ClearCut uses unmodified Qt 6 and PySide6 under the LGPL-3.0. They are installed as separate files in ClearCut's data
folder, where you can replace them with your own compatible build.*

## Icono

El icono de la v5.0 es propio. El de las versiones anteriores era de [Icons8](https://icons8.com) y ya no se incluye.
*The v5.0 icon is original. Earlier versions used one by Icons8, no longer included.*

## Marcas · Trademarks

YouTube, TikTok, Instagram, WhatsApp, PayPal, Binance, NVIDIA, Windows, macOS y las demás marcas son de sus dueños. ClearCut no
tiene relación con ellos ni está patrocinado por ellos. *All trademarks belong to their owners; ClearCut is not affiliated with
or endorsed by any of them.*
