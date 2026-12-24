"""
Donaciones a Qhero: los datos y cuándo se enseña la ventana.

La ventana sale sola tras un rato de uso, como mucho una vez al día. Si se marca
«No mostrar durante un mes», descansa 30 días. El botón «Apoyar» está siempre.
Los datos son los de la plantilla común de los proyectos de Qhero
(Arkemu, `docs/plantillas/donaciones-qhero.html`): si cambian allí, aquí también.
"""

import time

from core import settings

PAYPAL = "https://www.paypal.com/donate/?hosted_button_id=JKCLBWLEKAQ88"
BINANCE_ID, BINANCE_NICK = "352090370", "qhero256"
CRYPTO = [
    ("Bitcoin (BTC)", "13Umy2A2GhnmQUPDZnHzjof5SxhGTRgyot"),
    ("Ethereum (ETH)", "0x8222f011dff418454908674a58ecc9e53d447187"),
    ("Solana (SOL)", "6ingErDkFdGAcr9nJgCXSQSEMdm2nnqqVWdUAGgZ57Va"),
    ("BNB (BEP20)", "0x8222f011dff418454908674a58ecc9e53d447187"),
    ("USDT (TRC20)", "TNdAQhbHEwZWthxHDEyefYPLzMJKXkZrvN"),
    ("USDC (Solana)", "6ingErDkFdGAcr9nJgCXSQSEMdm2nnqqVWdUAGgZ57Va"),
]
DAY = 86400
REST = 30 * DAY         # lo que descansa al pedir «no mostrar»
WAIT_MS = 5 * 60_000    # minutos de uso antes de que salga sola


def due(now: float | None = None) -> bool:
    """¿Toca enseñarla sola?"""
    now = time.time() if now is None else now
    until, last = settings.get("donate_until", 0), settings.get("donate_last", 0)
    # Un reloj que se atrasó no puede callarla para siempre.
    return not (now < until <= now + REST + DAY or 0 <= now - last < DAY)


def shown(now: float | None = None) -> None:
    settings.set("donate_last", time.time() if now is None else now)


def rest(on: bool, now: float | None = None) -> None:
    settings.set("donate_until", ((time.time() if now is None else now) + REST) if on else 0)


def resting(now: float | None = None) -> bool:
    return settings.get("donate_until", 0) > (time.time() if now is None else now)
