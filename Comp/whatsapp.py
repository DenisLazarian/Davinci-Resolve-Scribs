"""
Envío de mensajes por WhatsApp Web con Playwright.

Instalación:
    pip install playwright
    playwright install chromium

La primera vez hay que escanear el QR. La sesión queda guardada en disco.
"""
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeout


# ---------- Configuración ----------

@dataclass
class Config:
    dominio: str = "https://web.whatsapp.com"
    carpeta_sesiones: str = "./sesiones"  # no la compartas: da acceso a tus cuentas
    timeout_ms: int = 15_000
    timeout_login_ms: int = 120_000


def configurar() -> Config:
    """Aquí se cambian el dominio y los ajustes."""
    return Config()


# Selectores juntos: WhatsApp Web cambia a menudo y así solo tocas aquí.
BUSCADOR = '#side [role="textbox"], #side input'
INPUT_MENSAJE = 'footer div[contenteditable="true"]'
BOTON_CONFIRMAR = 'button[aria-label="Programar mensaje"]'
BOTON_PROGRAMAR = re.compile(r"schedul|program", re.IGNORECASE)


# ---------- Mini funciones ----------

def abrir_whatsapp(page: Page, config: Config) -> None:
    """Carga WhatsApp Web (sin ningún chat abierto) y espera al login."""
    page.goto(config.dominio)
    page.locator(BUSCADOR).first.wait_for(timeout=config.timeout_login_ms)


def buscar_numero(page: Page, telefono: str, config: Config) -> None:
    """Busca el número y abre el chat. Si no aparece, usa el enlace directo."""
    buscador = page.locator(BUSCADOR).first
    buscador.click()
    buscador.fill(telefono)
    page.wait_for_timeout(2000)  # deja que carguen los resultados
    buscador.press("Enter")
    try:
        page.locator(INPUT_MENSAJE).wait_for(timeout=5000)
    except PlaywrightTimeout:
        abrir_chat_por_url(page, telefono, config)


def abrir_chat_por_url(page: Page, telefono: str, config: Config) -> None:
    """Sirve también para números que no tienes en contactos."""
    page.goto(f"{config.dominio}/send?phone={telefono}")
    page.locator(INPUT_MENSAJE).wait_for(timeout=60_000)


def seleccionar_input(page: Page):
    """Pone el cursor en la caja del mensaje y borra cualquier borrador."""
    caja = page.locator(INPUT_MENSAJE)
    caja.click()
    caja.press("ControlOrMeta+A")
    caja.press("Backspace")
    return caja


def anotar_mensaje(caja, mensaje: str) -> None:
    """Escribe el mensaje. Los saltos de línea van con Shift+Enter."""
    for i, linea in enumerate(mensaje.split("\n")):
        if i:
            caja.press("Shift+Enter")
        caja.press_sequentially(linea, delay=30)


def enviar_con_enter(page: Page, caja) -> None:
    caja.press("Enter")
    page.wait_for_timeout(1000)
    # El icono del reloj indica que el mensaje aún no ha salido
    page.wait_for_function(
        "() => !document.querySelector('#main span[data-icon=\"msg-time\"]')"
    )


def manana_a_las_9() -> datetime:
    """Mañana a las 09:00, según la hora de este ordenador."""
    return datetime.combine(date.today() + timedelta(days=1), time(9, 0))


def confirmar_con_tab(page: Page, max_tabs: int = 30) -> None:
    """Tabula hasta el botón de confirmar y solo entonces pulsa Enter."""
    page.wait_for_timeout(1500)  # deja que se abra el panel
    for _ in range(max_tabs):
        page.keyboard.press("Tab")
        etiqueta = page.evaluate(
            "() => document.activeElement?.getAttribute('aria-label')"
        )
        if etiqueta == "Programar mensaje":
            page.keyboard.press("Enter")
            page.locator(BOTON_CONFIRMAR).wait_for(state="hidden")
            return
    raise PlaywrightError("El foco no ha llegado a 'Programar mensaje'")


def programar_mensaje(page: Page, config: Config) -> None:
    """
    Programa el mensaje escrito para mañana a las 9:00, que es la fecha
    que WhatsApp propone por defecto en el panel.
    El selector del reloj no está verificado. Si falla, se termina a mano.
    Nunca se pulsa Enter (lo enviaría ya).
    """
    cuando = manana_a_las_9()
    try:
        boton = page.locator("footer").get_by_role("button", name=BOTON_PROGRAMAR)
        boton.first.click()
        print("Reloj pulsado, buscando el botón de confirmar...")
        confirmar_con_tab(page)
    except PlaywrightError as error:
        print(f"Detalle del fallo: {error}")
        print(f"No he podido programarlo solo. Prográmalo a mano para el "
              f"{cuando:%d/%m/%Y a las %H:%M}.")
        input("Cuando lo hayas confirmado en el navegador, pulsa Enter aquí...")


# ---------- Función principal ----------

def enviar_mensaje(page: Page, telefono: str, mensaje: str,
                   config: Config, programado: bool = False) -> None:
    """Implementa toda la lógica de envío para un teléfono."""
    numero = re.sub(r"\D", "", telefono)  # deja solo dígitos, con prefijo de país
    if not numero or not mensaje.strip():
        raise ValueError("Falta el teléfono o el mensaje")

    abrir_whatsapp(page, config)
    buscar_numero(page, numero, config)
    caja = seleccionar_input(page)
    anotar_mensaje(caja, mensaje)

    if programado:
        programar_mensaje(page, config)
    else:
        enviar_con_enter(page, caja)


# ---------- Sesiones ----------

def abrir_sesion(p, numero_emisor: str, config: Config):
    """Abre el navegador con la sesión guardada de ese número (QR la primera vez)."""
    numero = re.sub(r"\D", "", numero_emisor)
    if not numero:
        raise ValueError("Número emisor no válido")

    carpeta = Path(config.carpeta_sesiones) / numero
    if not carpeta.exists():
        print(f"Sesión nueva: escanea el QR con el teléfono {numero_emisor}")

    contexto = p.chromium.launch_persistent_context(str(carpeta), headless=False)
    page = contexto.pages[0] if contexto.pages else contexto.new_page()
    page.set_default_timeout(config.timeout_ms)
    return contexto, page


# ---------- Ejecución ----------

def main() -> None:
    config = configurar()

    # número emisor -> lista de (destinatario, mensaje)
    envios = {
        # "+34 622 222 222": [("+34 600 000 000", "Hola desde la cuenta 2.")],
    }

    with sync_playwright() as p:
        for emisor, mensajes in envios.items():
            contexto, page = abrir_sesion(p, emisor, config)
            try:
                for telefono, mensaje in mensajes:
                    try:
                        enviar_mensaje(page, telefono, mensaje, config, programado=True)
                        print(f"OK: {emisor} -> {telefono}")
                    except Exception as error:
                        print(f"Error {emisor} -> {telefono}: {error}")
                    page.wait_for_timeout(5000)  # pausa entre envíos
            finally:
                contexto.close()



def pasan_las_22_PM() -> bool:
    """Devuelve True si son las 22:00 o más tarde, según la hora local."""
    ahora = datetime.now().time()
    return ahora >= time(22, 0)

# ---------- Función para enviar un mensaje desde otro script ----------
def send_message(emit:str, dest: str, mensaje: str) -> None:
    config = configurar()

    with sync_playwright() as p:
        contexto, page = abrir_sesion(p, emit, config)
        page = contexto.pages[0] if contexto.pages else contexto.new_page()
        page.set_default_timeout(config.timeout_ms)

        try:
            enviar_mensaje(page, dest, mensaje, config, programado=pasan_las_22_PM())
            enviar_mensaje(page, emit, mensaje, config, programado=pasan_las_22_PM()) # Conservar una copia del mensaje enviado.
            print(f"OK: {dest}")
        except Exception as error:
            print(f"Error con {dest}: {error}")
        
        page.wait_for_timeout(5000)  # pausa entre envíos

        contexto.close()

