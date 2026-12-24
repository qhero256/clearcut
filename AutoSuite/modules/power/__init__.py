"""
Módulos potentes: IA opcional para quien tenga equipo.

Nada de esto viene instalado. La primera vez que se usa se baja lo justo:
un «paquete» (librerías, versiones y sumas fijadas en requirements/) y un
«modelo» (tamaño y suma SHA-256 fijados aquí). Cada paquete vive en su propia
carpeta de datos, así que borrarlo no toca el resto de la app.

Todos los modelos permiten uso comercial. Sin torch: solo onnxruntime.
"""

import hashlib
import os
import shutil
import sys
import tempfile
from pathlib import Path

from core import components, paths

HF = "https://huggingface.co/{}/resolve/{}/{}"
REQS = Path(__file__).resolve().parents[2] / "requirements"

_TOK = [("tokenizer.json", 2203239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
        ("vocabulary.txt", 459861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913")]

# clave: (repositorio, versión exacta, [(archivo, bytes, sha256)], licencia)
MODELS = {
    "whisper-tiny": ("Systran/faster-whisper-tiny", "d90ca5fe260221311c53c58e660288d3deb8d356", [
        ("config.json", 2249, "a73a28cdfe1c43ccc7202fa333d1f89c202477271407ae9a7f19afa52039cac8"),
        ("model.bin", 75538270, "dcb76c6586fc06cbdac6dd21f14cfd129cc4cdd9dce19bf4ffa62e59cbe6e6d1"), *_TOK], "MIT"),
    "whisper-base": ("Systran/faster-whisper-base", "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66", [
        ("config.json", 2309, "56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a"),
        ("model.bin", 145217532, "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9"), *_TOK], "MIT"),
    "whisper-small": ("Systran/faster-whisper-small", "536b0662742c02347bc0e980a01041f333bce120", [
        ("config.json", 2370, "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
        ("model.bin", 483546902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"), *_TOK], "MIT"),
    "whisper-turbo": ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf", [
        ("config.json", 2263, "b0253ea6c0d3bea6b1e19e91a02acfd3b53f4467362efcb5a3e6b16c9b3a9b7e"),
        ("model.bin", 1617884929, "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da"),
        ("preprocessor_config.json", 340, "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
        ("tokenizer.json", 2710337, "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd"),
        ("vocabulary.json", 1068114, "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1")], "MIT"),
    "selfie": ("onnx-community/mediapipe_selfie_segmentation", "be49485c8e027524be38591817fc5cd31bd9d00e", [
        ("onnx/model.onnx", 462352, "3241ac4ad8aa35bdaf33946776db29f7c283a413aa0b0dacb9483594b4531aad")], "Apache-2.0"),
    "modnet": ("Xenova/modnet", "fa2fa546052fba4c08921230a26cc69a333fca12", [
        ("onnx/model.onnx", 25888640, "07c308cf0fc7e6e8b2065a12ed7fc07e1de8febb7dc7839d7b7f15dd66584df9")], "Apache-2.0"),
    "birefnet": ("onnx-community/BiRefNet_lite-ONNX", "de15b22ba131738a16dff04aab8bdf8dc32e3ac1", [
        ("onnx/model.onnx", 224005088, "5600024376f572a557870a5eb0afb1e5961636bef4e1e22132025467d0f03333")], "MIT"),
    "voces": ("StemSplitio/htdemucs-ft-vocals-onnx", "2ef0d757d3e226d0da85fb8c71514f464fcabdd0", [
        ("htdemucs_ft_vocals_fp16weights.onnx", 165612636,
         "0cbe651f535415c9d26a7bb614f7d322dd5a080fa0298f2e50f478030a994dce")], "MIT"),
    "ampliar": ("CoderViking/realesr-general-x4v3-onnx", "c6a971706797c7502945a2b4c4274fce4900d4ab", [
        ("realesr-general-x4v3.onnx", 4866417, "1940a93ee08283a0a7286183186357b1688fe9fa8ede74604b424586aaddf112")],
        "BSD-3-Clause"),
}

# tarea: {calidad: (etiqueta, modelo, memoria recomendada en GB)}
QUALITY = {
    "subtitulos": {"rapida": ("Rápida", "whisper-tiny", 2), "buena": ("Buena", "whisper-base", 3),
                   "muy_buena": ("Muy buena", "whisper-small", 6), "maxima": ("La mejor", "whisper-turbo", 10)},
    "fondo": {"rapida": ("Rápida (personas)", "selfie", 2), "buena": ("Buena (personas)", "modnet", 4),
              "maxima": ("La mejor (personas y objetos)", "birefnet", 10)},
    "pistas": {"maxima": ("Alta", "voces", 6)},
    "ampliar": {"maxima": ("Alta", "ampliar", 6)},
}
DEFAULT = {"ligero": "rapida", "equilibrado": "buena", "potente": "maxima"}

PACKS = {       # paquete: MB aproximados de descarga
    "ia": 30, "ia-nvidia": 1500, "ia-windows": 32, "subtitulos": 45,
}
GPU_PACK = {"nvidia": "ia-nvidia", "directml": "ia-windows"}


def default(task: str, level: str) -> str:
    q = QUALITY[task]
    return DEFAULT[level] if DEFAULT[level] in q else next(iter(q))


def _model_dir(key: str) -> Path:
    return paths.models_dir() / f"{key}-{MODELS[key][1][:8]}"


def _pack_dir(name: str) -> Path:
    suma = hashlib.sha256((REQS / f"{name}.txt").read_bytes()).hexdigest()[:10]
    return paths.data_dir() / "packs" / f"{name}-{suma}"


def has_model(key: str) -> bool:
    d = _model_dir(key)
    return all((d / os.path.basename(f)).is_file() and (d / os.path.basename(f)).stat().st_size == n
               for f, n, _ in MODELS[key][2])


def has_pack(name: str) -> bool:
    return _pack_dir(name).is_dir()


def engine_pack() -> str:
    """Motor que se usará: el de la tarjeta gráfica si está instalado, o el del procesador."""
    return next((p for p in GPU_PACK.values() if has_pack(p)), "ia")


def pending_mb(task: str, quality: str) -> float:
    """Megas que faltan por bajar para esa tarea; 0 = lista para usar."""
    m = QUALITY[task][quality][1]
    faltan = 0 if has_model(m) else sum(n for _, n, _ in MODELS[m][2]) / 1e6
    packs = [engine_pack()] + (["subtitulos"] if task == "subtitulos" else [])
    return faltan + sum(PACKS[p] for p in packs if not has_pack(p))


def install_pack(name: str, progress=None) -> Path:
    dst = _pack_dir(name)
    if dst.is_dir():
        return dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix=".nuevo-", dir=dst.parent)
    try:
        components.pip_install(["-r", str(REQS / f"{name}.txt")], progress, "Preparando la IA",
                               ["--target", tmp, "--no-deps", "--require-hashes"])
        os.replace(tmp, dst)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for viejo in dst.parent.glob(f"{name}-*"):       # versiones anteriores del mismo paquete
        if viejo != dst and viejo.name[len(name) + 1:].isalnum() and len(viejo.name) == len(dst.name):
            shutil.rmtree(viejo, ignore_errors=True)
    return dst


def install_model(key: str, progress=None) -> Path:
    repo, rev, archivos, _ = MODELS[key]
    d = _model_dir(key)
    total, hecho = sum(n for _, n, _ in archivos), 0
    for f, n, sha in archivos:
        dst = d / os.path.basename(f)
        if not (dst.is_file() and dst.stat().st_size == n):
            def avisa(m, v, hecho=hecho, n=n):
                if progress:
                    progress(m, (hecho + v * n) / total)
            components.download(HF.format(repo, rev, f), dst, n, sha, avisa, "Descargando el modelo")
        hecho += n
    return d


def ensure(task: str, quality: str, progress=None) -> tuple[Path, object]:
    """
    Deja lista la tarea y devuelve (carpeta del modelo, progreso para el resto).

    Lo que haya que bajar ocupa el primer 30 % de la barra; si ya está todo, la
    barra entera es para el trabajo.
    """
    progress = progress or (lambda m, v: None)
    modelo = QUALITY[task][quality][1]
    packs = [engine_pack()] + (["subtitulos"] if task == "subtitulos" else [])
    pasos = [(install_pack, p) for p in packs if not has_pack(p)]
    pasos += [(install_model, modelo)] if not has_model(modelo) else []
    parte = .3 / len(pasos) if pasos else 0
    for i, (f, x) in enumerate(pasos):
        f(x, lambda m, v, i=i: progress(m, (i + v) * parte))
    for p in packs:
        d = str(_pack_dir(p))
        if d not in sys.path:
            sys.path.insert(0, d)
    ini = .3 if pasos else 0
    return _model_dir(modelo), lambda m, v: progress(m, ini + v * (1 - ini))


def session(model: Path, dml: bool = True):
    """Abre un modelo ONNX con lo mejor que haya; si la gráfica falla, con el procesador."""
    import onnxruntime as ort
    hay = ort.get_available_providers()
    if "CUDAExecutionProvider" in hay:
        ort.preload_dlls()
    quiero = [p for p in ("CUDAExecutionProvider", "DmlExecutionProvider" if dml else "") if p in hay]
    o = ort.SessionOptions()
    o.log_severity_level = 4
    o.intra_op_num_threads = max(1, (os.cpu_count() or 2) - 1) if not quiero else 0
    if "DmlExecutionProvider" in quiero:
        o.enable_mem_pattern = False
        o.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    for prov in ([*quiero, "CPUExecutionProvider"], ["CPUExecutionProvider"]):
        try:
            return ort.InferenceSession(str(model), o, providers=prov)
        except Exception:
            if len(prov) == 1:
                raise
    raise RuntimeError("No se pudo abrir el modelo.")


def used_mb() -> float:
    """Lo que ocupa en el disco todo lo descargado."""
    t = 0
    for raiz in (paths.data_dir() / "packs", paths.models_dir()):
        for d, _, fs in os.walk(raiz):
            t += sum(os.path.getsize(os.path.join(d, f)) for f in fs if not os.path.islink(os.path.join(d, f)))
    return t / 1e6


def remove_all() -> None:
    for d in (paths.data_dir() / "packs", paths.models_dir()):
        shutil.rmtree(d, ignore_errors=True)
