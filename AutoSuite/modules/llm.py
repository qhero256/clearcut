"""
Hablar con la IA que elija la persona: ChatGPT, Claude, Gemini… o una que corre en su propio equipo.

Casi todas entienden la misma petición (`/models` y `/chat/completions`); Claude, la suya. Se manda lo
mínimo —el modelo y los mensajes— porque cada una rechaza ajustes distintos.

La clave viaja en la cabecera y solo a la dirección de su servicio: por https (o a este mismo equipo) y
sin seguir desvíos, que la llevarían a otro sitio. Hay servicios que la repiten al contestar: se tapa.
Sin interfaz: lanza `RuntimeError` en español, y `BadKey` si lo que falla es la clave.
"""

import base64
import http.client
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from core.components import _ssl_context

MAX_REPLY = 8_000_000
LOCAL = ("localhost", "127.0.0.1", "::1")


@dataclass(frozen=True)
class Service:
    name: str
    base: str = ""
    keys: str = ""          # la página donde se crea la clave; en las del propio equipo, donde se descarga
    best: tuple = ()        # qué modelo se propone: el más nuevo del primer patrón que encaje
    prefix: str = ""        # cómo empiezan sus claves: así una clave no se manda a la empresa equivocada

    @property
    def local(self) -> bool:
        return urllib.parse.urlsplit(self.base).hostname in LOCAL


# Direcciones comprobadas una a una el 2026-12-24 (con una clave falsa contestan «clave incorrecta»).
SERVICES = {
    "openai": Service("ChatGPT (OpenAI)", "https://api.openai.com/v1", "https://platform.openai.com/api-keys",
                      (r"gpt-[\d.]+(-sol)?", r"gpt-.*")),
    "claude": Service("Claude (Anthropic)", "https://api.anthropic.com/v1", "https://platform.claude.com/settings/keys",
                      (r"claude-opus-\d+(-\d)?", r"claude-sonnet-.*", r"claude-.*"), "sk-ant-"),
    "gemini": Service("Gemini (Google)", "https://generativelanguage.googleapis.com/v1beta/openai", "https://aistudio.google.com/apikey",
                      (r"gemini-[\d.]+-flash", r"gemini-[\d.]+-\w+", r"gemini-.*"), "AIza"),
    "perplexity": Service("Perplexity", "https://api.perplexity.ai/orchestrator/v1", "https://console.perplexity.ai",
                          (r"perplexity/kimi-k[\d.]+", r"perplexity/glm-[\d.]+", r"perplexity/.*"), "pplx-"),
    "kimi": Service("Kimi (Moonshot)", "https://api.moonshot.ai/v1", "https://platform.kimi.ai/console/api-keys",
                    (r"kimi-k[\d.]+(-pro)?", r"kimi-.*")),
    "qwen": Service("Qwen (Alibaba)", "https://dashscope-intl.aliyuncs.com/compatible-mode/v1", "https://modelstudio.console.alibabacloud.com",
                    (r"qwen[\d.]+-max", r"qwen[\d.]*-plus", r"qwen.*")),
    "deepseek": Service("DeepSeek", "https://api.deepseek.com", "https://platform.deepseek.com/api_keys",
                        (r"deepseek-v[\d.]+(-flash|-pro)?", r"deepseek-chat", r"deepseek-.*")),
    "grok": Service("Grok (xAI)", "https://api.x.ai/v1", "https://console.x.ai", (r"grok-[\d.]+", r"grok-.*"), "xai-"),
    "mistral": Service("Mistral", "https://api.mistral.ai/v1", "https://console.mistral.ai/api-keys",
                       (r"mistral-large-latest", r"mistral-medium-latest", r"mistral-.*")),
    "glm": Service("GLM (Z.ai)", "https://api.z.ai/api/paas/v4", "https://z.ai/manage-apikey/apikey-list", (r"glm-[\d.]+", r"glm-.*")),
    "minimax": Service("MiniMax", "https://api.minimax.io/v1", "https://platform.minimax.io", (r"minimax-m[\d.]+", r"minimax-.*")),
    "cohere": Service("Cohere", "https://api.cohere.ai/compatibility/v1", "https://dashboard.cohere.com/api-keys", (r"command-a.*", r"command-.*")),
    "groq": Service("Groq", "https://api.groq.com/openai/v1", "https://console.groq.com/keys",
                    (r"openai/gpt-oss-120b", r".*(kimi|glm|qwen).*", r".*70b.*"), "gsk_"),
    "cerebras": Service("Cerebras", "https://api.cerebras.ai/v1", "https://cloud.cerebras.ai", (r".*glm-.*", r"gpt-oss-120b"), "csk-"),
    "together": Service("Together AI", "https://api.together.xyz/v1", "https://api.together.ai/settings/api-keys",
                        (r"moonshotai/kimi-k[\d.]+(-pro)?", r"zai-org/glm-[\d.]+", r"deepseek-ai/deepseek-v.*")),
    "nvidia": Service("NVIDIA", "https://integrate.api.nvidia.com/v1", "https://build.nvidia.com",
                      (r"moonshotai/kimi-k.*", r"z-ai/glm-.*", r"nvidia/nemotron-.*ultra.*"), "nvapi-"),
    "huggingface": Service("Hugging Face", "https://router.huggingface.co/v1", "https://huggingface.co/settings/tokens",
                           (r"moonshotai/kimi-k[\d.]+(-pro)?", r"zai-org/glm-[\d.]+", r"openai/gpt-oss-120b"), "hf_"),
    "openrouter": Service("OpenRouter", "https://openrouter.ai/api/v1", "https://openrouter.ai/settings/keys",
                          (r"openrouter/auto",), "sk-or-"),
    "ollama": Service("Ollama", "http://localhost:11434/v1", "https://ollama.com/download"),
    "lmstudio": Service("LM Studio", "http://localhost:1234/v1", "https://lmstudio.ai"),
}
OTHER = "otro"          # cualquier otro que hable como ChatGPT: la persona pone la dirección

# Lo que sale en las listas y no sirve para conversar: voz, dibujo, video, buscadores de parecidos, filtros…
_NO = re.compile(r"embed|whisper|tts|audio|speech|realtime|image|dall-?e|sora|veo|imagen|moderat|rerank|transcri|ocr|guard|safety"
                 r"|banana|lyria|music|native|robotics|computer-use|babbage|davinci|codex|video|asr|translat|deep-research|aqa|cyber"
                 r"|clip|detector|retriever|gliner|live|search|reward", re.I)


class BadKey(RuntimeError):
    pass


class Stopped(Exception):
    """La persona canceló: se deja de escuchar y el servicio deja de escribir (y de cobrar)."""


class _Quieto(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None         # el desvío llega como un error más


def other(url: str) -> Service:
    """El servicio que la persona añade a mano. Sin cifrar solo vale si es este mismo equipo."""
    url = url.strip().rstrip("/")
    try:
        u = urllib.parse.urlsplit(url)
        bien = u.hostname and not u.username and not u.query and not u.fragment and (u.port or 1) and url.isascii() and url.isprintable() \
            and " " not in url and (u.scheme == "https" or u.scheme == "http" and u.hostname in LOCAL)
    except ValueError:
        bien = False
    if not bien:
        raise RuntimeError("La dirección tiene que empezar por https:// (o por http://localhost si la IA está en este equipo).")
    return Service(u.hostname, url)


def clean_key(name: str, key: str) -> str:
    """La clave lista para usar. Avisa si es de otro servicio: no se le manda a quien no es."""
    key = key.strip()
    if not key.isascii() or not key.isprintable() or re.search(r"\s", key) or len(key) > 1000:
        raise BadKey("Eso no parece una clave: cópiala otra vez, entera y sin espacios.")
    suyo = max((s for s in SERVICES.values() if s.prefix and key.startswith(s.prefix)), key=lambda s: len(s.prefix), default=None)
    if suyo and name in SERVICES and suyo is not SERVICES[name]:
        raise BadKey(f"Esa clave es de {suyo.name}: elige ese servicio en la lista.")
    return key


def _headers(s: Service, key: str) -> dict:
    h = {"User-Agent": "ClearCut", "Accept": "application/json", "Content-Type": "application/json"}
    if s is SERVICES["claude"]:
        h |= {"x-api-key": key, "anthropic-version": "2023-06-01"}
    elif key:
        h["Authorization"] = f"Bearer {key}"
    return h


def _hide(text: str, key: str) -> str:
    """El aviso del servicio, corto, en una línea y sin la clave (ni entera ni a trozos: «sk-ab***yz»)."""
    if len(key) > 3:
        text = text.replace(key, "•••")
    text = re.sub(r"\b[\w-]{2,}\*{3,}[\w-]*|\b(sk|pk|xai|gsk|pplx|hf|csk|nvapi)[-_][\w-]{8,}", "•••", text)
    return " ".join(text.split())[:300]


def _detail(raw: bytes) -> str:
    """Lo que explica el servicio. Cada uno lo pone en un sitio."""
    try:
        d = json.loads(raw)
    except ValueError:
        return ""
    d = d[0] if isinstance(d, list) and d else d
    for k in ("error", "message", "detail", "title"):
        v = d.get(k) if isinstance(d, dict) else None
        v = v.get("message") if isinstance(v, dict) else v
        if isinstance(v, str) and v.strip():
            return v
    return ""


def _fail(s: Service, code: int, que: str, images: bool) -> RuntimeError:
    q = que.lower()
    que = que or f"error {code}"
    if code == 401 or code in (400, 403) and re.search(r"api.?key|authenti|authoriz|credential|token (expired|invalid)", q):
        return BadKey(f"{s.name} no acepta esa clave. Comprueba que esté entera y que siga activa.\n\n{que}")
    if code == 402 or re.search(r"insufficient|quota|credit|billing|balance|payment|spend", q) and code in (400, 403, 429):
        return RuntimeError(f"En {s.name} no queda saldo, o ya se gastó lo gratis de hoy. Ponle saldo en su página o elige otro modelo.\n\n{que}")
    if code == 429:
        return RuntimeError(f"{s.name} pide ir más despacio: espera un minuto y vuelve a intentarlo.\n\n{que}")
    if code == 413 or code in (400, 422) and re.search(r"context|too (long|large|many tokens)|maximum.*(token|length)|exceed", q):
        return RuntimeError(f"El video es demasiado largo para este modelo de {s.name}: elige uno más grande.\n\n{que}")
    if images and code in (400, 404, 415, 422):
        return RuntimeError(f"Este modelo de {s.name} no acepta imágenes. Apaga «Enseñarle imágenes del video» o elige otro modelo.\n\n{que}")
    if code == 404:
        return RuntimeError(f"{s.name} no tiene ese modelo, o tu cuenta no puede usarlo. Elige otro.\n\n{que}")
    if code >= 500:
        return RuntimeError(f"{s.name} está saturado o caído. Vuelve a intentarlo en un rato.\n\n{que}")
    return RuntimeError(f"{s.name} no ha podido contestar.\n\n{que}")


def _read(r, stop=None) -> list:
    """Lo que contesta, venga de una vez o a trozos («data: {…}» en cada línea)."""
    trozos, entero, n = [], [], 0
    while line := r.readline(MAX_REPLY + 1):
        n += len(line)
        if n > MAX_REPLY:
            raise ValueError
        if stop and stop():
            raise Stopped
        if line.startswith(b"data:"):
            if line[5:].strip() == b"[DONE]":
                break
            trozos.append(json.loads(line[5:]))
        else:
            entero.append(line)
    return trozos or [json.loads(b"".join(entero))]


def _call(s: Service, path: str, key: str, body: dict | None = None, timeout: float = 30, images: bool = False, stop=None) -> list:
    if stop and stop():         # se canceló mientras se preparaba: que no salga nada
        raise Stopped
    url = s.base + path
    if urllib.parse.urlsplit(url).scheme != "https" and not s.local:
        raise RuntimeError("La dirección tiene que empezar por https:// (o por http://localhost si la IA está en este equipo).")
    piezas = [_Quieto, urllib.request.HTTPSHandler(context=_ssl_context())]
    if s.local:
        piezas.append(urllib.request.ProxyHandler({}))      # lo de este equipo no sale por el proxy de la empresa
    try:
        req = urllib.request.Request(url, None if body is None else json.dumps(body).encode(), _headers(s, key))
        with urllib.request.build_opener(*piezas).open(req, timeout=timeout) as r:
            return _read(r, stop)
    except urllib.error.HTTPError as e:
        try:
            raw = e.read(100_000)
        except (OSError, http.client.HTTPException):
            raw = b""
        raise _fail(s, e.code, _hide(_detail(raw), key), images) from None
    except (ValueError, RecursionError):
        raise RuntimeError(f"{s.name} contestó algo que no se entiende. Comprueba la dirección o elige otro modelo.") from None
    except TimeoutError:
        raise RuntimeError(f"{s.name} tarda demasiado en contestar. Vuelve a intentarlo o pide menos cosas de una vez.") from None
    except (OSError, http.client.HTTPException):
        if s.local:
            raise RuntimeError(f"{s.name} no contesta. Ábrelo en este equipo, con un modelo descargado, y vuelve a intentarlo.") from None
        raise RuntimeError(f"No se pudo hablar con {s.name}. Revisa la conexión a internet.") from None


def models(s: Service, key: str = "") -> list[str]:
    """Los modelos con los que se puede conversar, por orden alfabético."""
    d = _call(s, "/models?limit=1000" if s is SERVICES["claude"] else "/models", key)[0]
    d = d if isinstance(d, list) else (d.get("data") or d.get("models") or []) if isinstance(d, dict) else []
    todos, bien = set(), set()
    for m in d if isinstance(d, list) else []:
        n = (m.get("id") or m.get("name")) if isinstance(m, dict) else m
        if not isinstance(n, str) or not n.isprintable() or not 0 < len(n) <= 200:
            continue
        n = n.removeprefix("models/")
        todos.add(n)
        arq = m.get("architecture") if isinstance(m, dict) else None
        sale = arq.get("output_modalities") if isinstance(arq, dict) else None
        if not _NO.search(n) and (not isinstance(sale, list) or "text" in sale) and \
                (not isinstance(m, dict) or m.get("type") not in ("image", "embedding", "moderation", "rerank", "audio", "video", "transcribe")):
            bien.add(n)
    return sorted(bien or todos, key=str.lower)


def best(s: Service, names: list[str]) -> str:
    """El que se propone: el de número más alto de la familia recomendada."""
    for p in s.best:
        r = [n for n in names if re.fullmatch(p, n, re.I)]
        if r:
            return max(r, key=lambda n: ([float(x) for x in re.findall(r"\d+(?:\.\d+)?", n)], -len(n)))
    return names[0] if names else ""


def _content(text: str, images, claude: bool):
    if not images:
        return text
    r = [{"type": "text", "text": text}]
    for nota, jpg in images:
        b = base64.b64encode(jpg).decode()
        r += [{"type": "text", "text": nota},
              {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b}} if claude else
              {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b}"}}]
    return r


def _words(c) -> str:
    """El texto de un mensaje o de un trozo: suelto o en partes (las que solo son «pensar» no cuentan)."""
    if isinstance(c, list):
        return "".join(p["text"] for p in c if isinstance(p, dict) and p.get("type") == "text" and isinstance(p.get("text"), str))
    return c if isinstance(c, str) else ""


def ask(s: Service, key: str, model: str, system: str, turns: list[tuple[str, str]], images=(), stop=None, timeout: float = 600) -> str:
    """
    `turns`: [("user" | "assistant", texto), …]. Las `images`, [(qué son, JPEG), …], van con el primer mensaje.
    Se pide a trozos: un modelo que piensa varios minutos no deja la línea muda, y `stop` puede cortarlo.
    """
    claude = s is SERVICES["claude"]
    ms = [{"role": q, "content": _content(x, images if i == 0 else (), claude)} for i, (q, x) in enumerate(turns)]
    ms = {"max_tokens": 32000, "system": system, "messages": ms} if claude else {"messages": [{"role": "system", "content": system}, *ms]}
    texto, fin, fallo = [], "", None
    for d in _call(s, "/messages" if claude else "/chat/completions", key, {"model": model, "stream": True, **ms}, timeout, bool(images), stop):
        d = d if isinstance(d, dict) else {}
        if claude:
            m = d.get("delta") if isinstance(d.get("delta"), dict) else {}
            texto.append(_words(m.get("text")))
            fin = m.get("stop_reason") or fin
        else:
            c = d.get("choices")
            c = c[0] if isinstance(c, list) and c and isinstance(c[0], dict) else {}
            m = c.get("delta") or c.get("message")
            m = m if isinstance(m, dict) else {}
            texto.append(_words(m.get("content")))
            fin = "refusal" if m.get("refusal") else c.get("finish_reason") or fin
            d = c if c.get("error") else d
        fallo = d if d.get("error") else fallo      # hay servicios que contestan «bien» y meten el fallo dentro
    if fallo:
        e = fallo["error"]
        code = e.get("code") if isinstance(e, dict) else 0
        code = code if isinstance(code, int) and 400 <= code < 600 else 529 if "overloaded" in str(e) else 400
        raise _fail(s, code, _hide(_detail(json.dumps(fallo).encode()), key), bool(images))
    if fin in ("length", "max_tokens", "model_context_window_exceeded"):
        raise RuntimeError(f"La respuesta de {s.name} llegó cortada: pide menos cosas de una vez o elige un modelo más grande.")
    if fin in ("refusal", "content_filter"):
        raise RuntimeError(f"{s.name} no ha querido hacer esto. Pídelo de otra forma o prueba con otra IA.")
    r = re.sub(r"^\s*<think>.*?</think>", "", "".join(texto), flags=re.S).strip()
    if not r:
        raise RuntimeError(f"{s.name} no contestó nada. Vuelve a intentarlo o elige otro modelo.")
    return r
