"""Envía un mensaje de WhatsApp a un contacto usando Playwright.

La primera vez hay que escanear el QR. La sesión queda guardada en
"perfil_whatsapp" (o "perfil_whatsapp_equipo" si la sesión no es propia).

    from whatsapp import enviar_mensaje
    enviar_mensaje("Laura", "Hola, ya está todo listo.")

Los nombres se buscan en contacts.json, por ejemplo:
    {"Laura": "+34600000000"}
"""

from __future__ import annotations

import json
import sys
import time
import unicodedata
from pathlib import Path

from playwright.sync_api import sync_playwright

DIR_SCRIPT = Path(__file__).resolve().parent
CONTACTOS_FILE = DIR_SCRIPT / "contacts.json"
PERFIL_MIO = DIR_SCRIPT / "perfil_whatsapp"
PERFIL_EQUIPO = DIR_SCRIPT / "perfil_whatsapp_equipo"
URL = "https://web.whatsapp.com"
CANALES = ["chrome", "msedge", "chromium"]
ESPERA_S = 180

CHAT_SELECTORS = [
    'div[aria-label="Chat list"]',
    'div[aria-label="Lista de chats"]',
    '[data-testid="chat-list"]',
    "#pane-side",
]
QR_SELECTORS = [
    'canvas[aria-label*="QR" i]',
    '[data-testid="qr-code"]',
    'div:has-text("Escanea este código QR")',
]
COMPOSER_SELECTORS = [
    'div#primary div[contenteditable="true"][data-testid="conversation-compose-box-input"]',
    'div#primary div[aria-label="Escribe un mensaje"]',
    'div#primary [role="textbox"][contenteditable="true"]',
    'div[contenteditable="true"][data-testid="conversation-compose-box-input"]',
]
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def _log(mensaje: str) -> None:
    print(mensaje, flush=True)


def _clave(texto: object) -> str:
    """Compara nombres sin acentos ni distinción de mayúsculas."""
    descompuesto = unicodedata.normalize("NFD", str(texto))
    sin_acentos = "".join(
        c for c in descompuesto if unicodedata.category(c) != "Mn"
    )
    return sin_acentos.casefold().strip()


def _numero_de(contacto: str) -> str:
    """Devuelve el teléfono tal cual está en contacts.json (+34...)."""
    nombre = str(contacto).strip()
    datos = json.loads(CONTACTOS_FILE.read_text(encoding="utf-8"))

    for clave, valor in datos.items():
        if str(clave).startswith("_") or _clave(clave) != _clave(nombre):
            continue
        if isinstance(valor, dict):
            valor = (
                valor.get("phone")
                or valor.get("telefono")
                or valor.get("numero")
            )
        if not valor:
            raise ValueError(f"El contacto {clave!r} no tiene teléfono en contacts.json.")
        return str(valor).strip()

    raise ValueError(f"{nombre!r} no está en {CONTACTOS_FILE.name}.")


def _visible(page, selectores):
    for selector in selectores:
        try:
            locator = page.locator(selector)
            if locator.count() and locator.first.is_visible():
                return locator.first
        except Exception:
            pass
    return None


def _abrir_navegador(p, perfil: Path):
    perfil.mkdir(parents=True, exist_ok=True)
    errores = []
    for canal in CANALES:
        try:
            return p.chromium.launch_persistent_context(
                user_data_dir=str(perfil),
                channel=None if canal == "chromium" else canal,
                headless=False,
                viewport={"width": 1440, "height": 900},
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--no-first-run",
                    "--no-default-browser-check",
                ],
            )
        except Exception as exc:
            errores.append(f"{canal}: {exc}")
    raise RuntimeError("No se pudo abrir el navegador.\n" + "\n".join(errores))


def _asegurar_sesion(page) -> None:
    _log("Abriendo WhatsApp Web...")
    page.goto(URL, wait_until="domcontentloaded", timeout=120000)

    limite = time.time() + ESPERA_S
    qr_anunciado = False
    while time.time() < limite:
        if _visible(page, CHAT_SELECTORS):
            _log("Sesión de WhatsApp lista.")
            return
        if not qr_anunciado and _visible(page, QR_SELECTORS):
            _log("Escanea el código QR en la ventana del navegador.")
            qr_anunciado = True
        page.wait_for_timeout(1000)

    raise TimeoutError(f"No se vinculó WhatsApp en {ESPERA_S} segundos.")


def _enviar_chat(page, numero: str, mensaje: str) -> None:
    # WhatsApp espera el número sin el "+" delante.
    page.goto(
        f"{URL}/send?phone={numero.lstrip('+')}",
        wait_until="domcontentloaded",
        timeout=120000,
    )

    limite = time.time() + ESPERA_S
    caja = None
    while time.time() < limite and caja is None:
        caja = _visible(page, COMPOSER_SELECTORS)
        if caja is None:
            page.wait_for_timeout(500)
    if caja is None:
        raise TimeoutError("No apareció la caja de texto del chat.")

    caja.click()
    page.keyboard.press("Control+A")
    page.keyboard.press("Delete")
    for indice, linea in enumerate(mensaje.split("\n")):
        if indice:
            page.keyboard.press("Shift+Enter")
        if linea:
            page.keyboard.insert_text(linea)

    # El cursor sigue en la caja: Enter envía, Shift+Enter ya se usó para las líneas.
    page.keyboard.press("Enter")

    limite = time.time() + 15
    while time.time() < limite:
        try:
            pendiente = (caja.inner_text(timeout=1000) or "").strip()
        except Exception:
            pendiente = ""
        if not pendiente:
            _log("Mensaje enviado.")
            return
        page.wait_for_timeout(250)

    raise RuntimeError("El mensaje no terminó de enviarse.")


def enviar_mensaje(contacto: str, mensaje: str, sesion_mia: bool = True) -> bool:
    """Envía `mensaje` al contacto indicado por su nombre en contacts.json.

    `sesion_mia=True` usa el perfil personal; False usa el del equipo.
    """
    numero = _numero_de(contacto)
    perfil = PERFIL_MIO if sesion_mia else PERFIL_EQUIPO

    with sync_playwright() as p:
        contexto = _abrir_navegador(p, perfil)
        contexto.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', { get: () => undefined });"
        )
        page = contexto.pages[0] if contexto.pages else contexto.new_page()
        page.set_default_timeout(60000)

        try:
            _asegurar_sesion(page)
            _enviar_chat(page, numero, str(mensaje))
        finally:
            contexto.close()

    return True


# enviar_mensaje("Laura", "Hola des de python 333")