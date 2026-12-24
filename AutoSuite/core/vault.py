"""
Las claves de los servicios de IA, donde cada sistema guarda sus contraseñas: Administrador de
credenciales (Windows), Llavero (Mac) o el anillo de claves del escritorio (Linux).

Nunca van a `settings.json`: ahí solo queda la lista de servicios que tienen clave, para poder borrarlas
al desinstalar (`uninstall.sh` y `uninstall.ps1` leen esa misma lista). Sin llavero, la clave dura hasta
cerrar la app. El llavero puede parar a pedir la contraseña del equipo: se llama desde un hilo.
"""

from core import settings

SERVICE = "ClearCut"
LIST = "ai_keys"
_ram: dict[str, str] = {}


def save(name: str, key: str) -> bool:
    """True: queda guardada. False: aquí no hay llavero y solo dura hasta cerrar la app."""
    _ram[name] = key
    nombres = settings.get(LIST, [])
    if name not in nombres:         # antes que la clave: si algo se corta, el desinstalador sabrá buscarla
        settings.set(LIST, [*nombres, name])
    try:
        import keyring
        keyring.set_password(SERVICE, name, key)
        if keyring.get_password(SERVICE, name) == key:
            return True
    except Exception:               # sin llavero, bloqueado o cancelado por la persona
        pass
    return False


def load(name: str) -> str:
    if name not in _ram and name in settings.get(LIST, []):
        try:
            import keyring
            _ram[name] = keyring.get_password(SERVICE, name) or ""
        except Exception:
            return ""               # quizá canceló: la próxima vez se vuelve a pedir
    return _ram.get(name, "")


def remove(name: str) -> bool:
    """False: el llavero no dejó borrarla y ahí sigue."""
    _ram.pop(name, None)
    if name not in settings.get(LIST, []):
        return True
    try:
        import keyring
        if keyring.get_password(SERVICE, name) is not None:
            keyring.delete_password(SERVICE, name)
    except ImportError:
        pass
    except Exception as e:
        if type(e).__name__ != "NoKeyringError":        # sin llavero no hay nada que borrar
            return False
    settings.set(LIST, [n for n in settings.get(LIST, []) if n != name])
    return True


def clear() -> bool:
    """Todas, al desinstalar."""
    return all([remove(n) for n in list(settings.get(LIST, []))])
