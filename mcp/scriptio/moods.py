"""Deteccion heuristica de estados de animo en acotaciones.

Ni Trelby ni yWriter guardan el estado de animo de un personaje en un campo
propio: solo hay texto libre (acotaciones en Trelby, texto de escena sin tipo
en yWriter). Este modulo ofrece un vocabulario y una funcion de deteccion
comunes a los dos servidores, siempre etiquetada como estimacion.
"""
from __future__ import annotations

MOOD_WORDS = {
    "alegre": ("alegre", "alegria", "happy", "cheerful", "smiling"),
    "triste": ("triste", "tristeza", "sad", "crying", "llorando"),
    "enfadado": ("enfadado", "enfadada", "enfado", "angry", "furious", "irritado"),
    "nervioso": ("nervioso", "nerviosa", "nervios", "nervous", "ansioso", "ansiosa"),
    "asustado": ("asustado", "asustada", "miedo", "scared", "afraid", "panic"),
    "cansado": ("cansado", "cansada", "agotado", "agotada", "tired", "exhausted"),
    "sorprendido": (
        "sorprendido",
        "sorprendida",
        "sorpresa",
        "surprised",
        "shocked",
    ),
    "calmo": ("calmo", "calma", "tranquilo", "tranquila", "calm", "quiet", "sereno"),
    "confiado": ("confiado", "confiada", "seguro", "segura", "confident", "sure"),
    "ironico": ("ironico", "ironica", "ironia", "ironic", "sarcastic"),
}


def detect_moods(text: str) -> list[str]:
    """Estados de animo que se mencionan en un texto (heuristica)."""
    lowered = text.lower()
    found = []
    for mood, words in MOOD_WORDS.items():
        if any(word in lowered for word in words):
            found.append(mood)
    return found
