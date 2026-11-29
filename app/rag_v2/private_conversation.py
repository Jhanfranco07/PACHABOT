"""Narrow, deterministic local conversation outside the documentary graph."""

import re
import unicodedata


LOCAL_REPLIES = {
    "hola": "¡Hola! Soy PachaBot, tu asistente virtual municipal. 😊 Puedo orientarte sobre comercio ambulatorio en Pachacámac. ¿En qué puedo ayudarte?",
    "hola pachabot": "¡Hola! Soy PachaBot. 😊 ¿Qué consulta tienes sobre comercio ambulatorio en Pachacámac?",
    "que tal": "¡Muy bien, gracias! Estoy aquí para ayudarte con tus consultas sobre comercio ambulatorio. ¿Qué te gustaría saber?",
    "como estas": "¡Bien, gracias por preguntar! ¿En qué puedo ayudarte hoy?",
    "tengo otra consulta": "Claro, cuéntame tu nueva consulta. Si necesitas orientación sobre un trámite, puedes describirlo con tus propias palabras.",
    "buenos dias": "¡Buenos días! Soy PachaBot. 😊 ¿En qué puedo ayudarte con tu consulta sobre comercio ambulatorio?",
    "buenas tardes": "¡Buenas tardes! Soy PachaBot. ¿En qué puedo ayudarte?",
    "buenas noches": "¡Buenas noches! Soy PachaBot. ¿En qué puedo ayudarte?",
    "gracias": "¡Con gusto! Si tienes otra consulta, escríbeme.",
    "muchas gracias": "¡Con gusto! Si tienes otra consulta, escríbeme.",
    "adios": "¡Hasta luego! Si necesitas otra orientación, aquí estaré.",
    "hasta luego": "¡Hasta luego!",
    "que puedes hacer": "Puedo ayudarte a consultar documentación sobre comercio ambulatorio en Pachacámac. Pregúntame por un trámite, zona u ordenanza; si no encuentro evidencia suficiente, te lo diré.",
    "en que me puedes ayudar": "Puedes preguntarme sobre comercio ambulatorio, por ejemplo sobre autorizaciones o zonas. Responderé con referencias documentales cuando haya evidencia suficiente.",
    "ayuda": "Escribe tu pregunta sobre comercio ambulatorio con tus propias palabras. Por ejemplo, indica el trámite o la zona que quieres consultar.",
    "como empezar": "Escribe tu pregunta sobre comercio ambulatorio con tus propias palabras. Si se trata de un trámite, indícame cuál.",
    "necesito ayuda para comenzar": "Escribe tu pregunta sobre comercio ambulatorio con tus propias palabras. Si se trata de un trámite, indícame cuál.",
}

CLARIFICATION = ("¿Sobre qué trámite, autorización o tema deseas consultar? "
                 "Escribe la pregunta completa para buscar la documentación correspondiente.")


def normalize(text: str) -> str:
    value = unicodedata.normalize("NFKD", text.casefold())
    value = "".join(char for char in value if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", value))


def local_reply(text: str) -> str | None:
    # Exact full-message matches: a greeting followed by a legal question
    # cannot take this branch and must continue to document retrieval.
    return LOCAL_REPLIES.get(normalize(text))


def is_followup(text: str) -> bool:
    normalized = normalize(text)
    return bool(re.match(r"^(y |y que |que hay de |y para |y cuanto |y como )", normalized)
                or re.search(r"\b(eso|esa autorizacion|ese tramite|lo mismo|tramitarlo|solicitarlo)\b", normalized)
                or normalized in {"cuanto cuesta", "como se solicita", "como lo solicito",
                                  "donde puedo tramitarlo", "cuanto demora", "cual es el plazo",
                                  "cuanto", "donde", "cuando", "hasta cuando"})


def is_simplification_request(text: str) -> bool:
    value = normalize(text)
    if re.search(r"\b(cuanto cuesta|costo|precio|plazo|requisitos?|sanciones?|zonas?|renovar|renovacion|solicitar|tramitar|donde)\b", value):
        return False
    return bool(re.match(r"^(pero )?(explicame|explicalo|explicamelo|no entendi|dame un ejemplo)\b", value)
                or value.startswith(("puedes explicarlo mas facil", "puedes explicarmelo mas facil")))


def resolve_followup(text: str, previous_question: str | None, max_bytes: int) -> tuple[str | None, bool]:
    if not is_followup(text):
        return text.strip(), False
    if not previous_question:
        return None, True
    resolved = (f"Pregunta actual para responder: {text.strip()}\n"
                f"Contexto anafórico de la pregunta anterior del usuario, no una segunda pregunta a responder: "
                f"{previous_question.strip()}")
    if len(resolved.encode("utf-8")) > max_bytes:
        return None, True
    return resolved, True
