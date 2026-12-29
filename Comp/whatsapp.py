from pywhatkit import sendwhatmsg_instantly
from time import sleep

def send_whatsapp_message(contact: str, message: str) -> bool:
    """Envía un mensaje de WhatsApp a un contacto.

    contact: número de teléfono en formato internacional (ej. +34616758698)
    message: texto del mensaje a enviar.
    """
    try:
        # Import perezoso: pywhatkit comprueba internet al importarse y no debe
        # impedir que el formulario arranque sin conexión.
        print("enviar mensaje de whatsapp")

        sendwhatmsg_instantly(contact, message, wait_time=20, tab_close=True, close_time=10)
        print(f"Mensaje enviado a {contact}")
        return True
    except Exception as e:
        print(f"No se pudo enviar el mensaje a {contact}: {e}")
        return False

