"""Quién hace ClearCut, con qué licencia y con qué piezas de otros. Lo enseña «Acerca de»."""

NAME = "ClearCut"
VERSION = "5.1.1"
AUTHOR = "Qhero"
SITE = "https://qhero.net"
REPO = "https://github.com/qhero256/clearcut"
REPORT = "https://qhero.net/contactanos/"
YEAR = "2026"

# (nombre, para qué, licencia, página). La lista completa, paquete a paquete, está en TERCEROS.md;
# `tests/test_legal.py` comprueba que no falte ninguno.
PARTS = [
    ("Qt 6 · PySide6 · shiboken6", "Ventanas y controles", "LGPL-3.0", "https://doc.qt.io/qtforpython-6/"),
    ("PyAV", "Leer y escribir video", "BSD-3-Clause", "https://github.com/PyAV-Org/PyAV"),
    ("FFmpeg · x264 · x265", "Códecs de video y sonido", "GPL-2.0 o posterior y LGPL-2.1", "https://ffmpeg.org/legal.html"),
    ("imageio-ffmpeg", "Trae FFmpeg si el equipo no lo tiene", "BSD-2-Clause", "https://github.com/imageio/imageio-ffmpeg"),
    ("NumPy", "Cálculo", "BSD-3-Clause", "https://numpy.org"),
    ("Pillow", "Imágenes", "MIT-CMU", "https://python-pillow.github.io"),
    ("soundfile · libsndfile", "Leer y escribir sonido", "BSD-3-Clause y LGPL-2.1", "https://github.com/bastibe/python-soundfile"),
    ("sounddevice · PortAudio", "Oír y grabar", "MIT", "https://github.com/spatialaudio/python-sounddevice"),
    ("cffi · pycparser · typing-extensions", "Piezas internas", "MIT, BSD-3-Clause y PSF-2.0", "https://cffi.readthedocs.io"),
    ("libxcb-cursor", "Abrir ventanas en Linux", "MIT", "https://xcb.freedesktop.org"),
    ("certifi", "Descargas seguras", "MPL-2.0", "https://github.com/certifi/python-certifi"),
    ("uv · Python", "Preparar el programa", "MIT o Apache-2.0, y PSF-2.0", "https://github.com/astral-sh/uv"),
    ("keyring · jaraco · more-itertools", "Guardar la clave de la IA en el llavero del sistema", "MIT", "https://github.com/jaraco/keyring"),
    ("cryptography · SecretStorage · jeepney · pywin32-ctypes", "Hablar con el llavero de Linux y de Windows",
     "Apache-2.0 o BSD-3-Clause, y MIT", "https://cryptography.io"),
    ("DeepFilterNet 3", "Limpiar la voz", "MIT o Apache-2.0", "https://github.com/Rikorose/DeepFilterNet"),
    ("ONNX Runtime", "Motor de los módulos potentes", "MIT", "https://onnxruntime.ai"),
    ("NVIDIA CUDA · cuDNN", "Usar la tarjeta gráfica (solo si se instala)", "Licencia de NVIDIA", "https://docs.nvidia.com/cuda/eula/"),
    ("faster-whisper · CTranslate2 · Tokenizers", "Subtítulos", "MIT y Apache-2.0", "https://github.com/SYSTRAN/faster-whisper"),
    ("Whisper", "Modelo de subtítulos", "MIT", "https://github.com/openai/whisper"),
    ("MediaPipe Selfie Segmentation · MODNet", "Modelos para quitar el fondo", "Apache-2.0", "https://github.com/ZHKKKe/MODNet"),
    ("BiRefNet", "Modelo para quitar el fondo", "MIT", "https://github.com/ZhengPeng7/BiRefNet"),
    ("Demucs", "Modelo para separar voz y música", "MIT", "https://github.com/facebookresearch/demucs"),
    ("Real-ESRGAN", "Modelo para ampliar", "BSD-3-Clause", "https://github.com/xinntao/Real-ESRGAN"),
    ("Inter · Montserrat · Poppins · Anton…", "Tipos de letra", "SIL OFL 1.1", "https://fonts.google.com"),
]
