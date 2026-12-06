"""Comparacion entre dos guiones Trelby.

Trelby tiene `Screenplay.compareScripts()`, que genera un PDF con las
diferencias entre dos guiones a partir del diff unificado de su texto
formateado. Aqui se reproduce ese diff y, ademas, se ofrece una comparacion
a nivel de elemento (igual, cambiado, anadido, eliminado), que es la que
puede aprovechar una IA para detectar cambios entre borradores.
"""
from __future__ import annotations

import difflib

from trelby_export import export_text
from trelby_format import TrelbyScript

# Dos elementos se consideran "cambiados" cuando al menos esta fraccion de
# su texto coincide; por debajo, se cuentan como uno eliminado y otro anadido.
SIMILARITY_THRESHOLD = 0.5


def unified_diff(script_a: TrelbyScript, script_b: TrelbyScript) -> list[str]:
    """Diff unificado del texto formateado, igual que usa Trelby."""
    lines_a = export_text(script_a).split("\n")
    lines_b = export_text(script_b).split("\n")
    return list(difflib.unified_diff(lines_a, lines_b, lineterm=""))


def compare_elements(script_a: TrelbyScript, script_b: TrelbyScript) -> list[dict]:
    """Compara elemento a elemento los dos guiones.

    Cada elemento de la salida lleva su estado (`equal`, `changed`, `added`
    o `removed`), su tipo y los textos de los dos lados.
    """
    items_a = [(element.type, element.rendered) for element in script_a.elements]
    items_b = [(element.type, element.rendered) for element in script_b.elements]
    matcher = difflib.SequenceMatcher(
        a=[text for _, text in items_a], b=[text for _, text in items_b], autojunk=False
    )
    result: list[dict] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                result.append(
                    {
                        "status": "equal",
                        "type": items_a[i1 + offset][0],
                        "index_a": i1 + offset,
                        "index_b": j1 + offset,
                        "text_a": items_a[i1 + offset][1],
                        "text_b": items_b[j1 + offset][1],
                    }
                )
            continue
        pairs = min(i2 - i1, j2 - j1)
        for offset in range(pairs):
            text_a = items_a[i1 + offset][1]
            text_b = items_b[j1 + offset][1]
            ratio = difflib.SequenceMatcher(None, text_a, text_b).ratio()
            if ratio >= SIMILARITY_THRESHOLD:
                result.append(
                    {
                        "status": "changed",
                        "type": items_a[i1 + offset][0],
                        "index_a": i1 + offset,
                        "index_b": j1 + offset,
                        "text_a": text_a,
                        "text_b": text_b,
                        "similarity": round(ratio, 3),
                    }
                )
            else:
                result.append(
                    {
                        "status": "removed",
                        "type": items_a[i1 + offset][0],
                        "index_a": i1 + offset,
                        "index_b": None,
                        "text_a": text_a,
                        "text_b": None,
                        "similarity": round(ratio, 3),
                    }
                )
                result.append(
                    {
                        "status": "added",
                        "type": items_b[j1 + offset][0],
                        "index_a": None,
                        "index_b": j1 + offset,
                        "text_a": None,
                        "text_b": text_b,
                        "similarity": round(ratio, 3),
                    }
                )
        for offset in range(pairs, i2 - i1):
            result.append(
                {
                    "status": "removed",
                    "type": items_a[i1 + offset][0],
                    "index_a": i1 + offset,
                    "index_b": None,
                    "text_a": items_a[i1 + offset][1],
                    "text_b": None,
                }
            )
        for offset in range(pairs, j2 - j1):
            result.append(
                {
                    "status": "added",
                    "type": items_b[j1 + offset][0],
                    "index_a": None,
                    "index_b": j1 + offset,
                    "text_a": None,
                    "text_b": items_b[j1 + offset][1],
                }
            )
    return result


def compare_scripts(script_a: TrelbyScript, script_b: TrelbyScript) -> dict:
    """Compara dos guiones y devuelve el resumen y el detalle de cambios."""
    elements = compare_elements(script_a, script_b)
    summary = {
        "equal": 0,
        "changed": 0,
        "added": 0,
        "removed": 0,
        "words_added": 0,
        "words_removed": 0,
    }
    for entry in elements:
        summary[entry["status"]] += 1
        if entry["status"] in ("changed", "added"):
            summary["words_added"] += len((entry["text_b"] or "").split())
        if entry["status"] in ("changed", "removed"):
            summary["words_removed"] += len((entry["text_a"] or "").split())
    summary["elements_a"] = len(script_a.elements)
    summary["elements_b"] = len(script_b.elements)
    summary["identical"] = summary["changed"] == 0 and summary["added"] == 0 and (
        summary["removed"] == 0
    )
    diff = unified_diff(script_a, script_b)
    return {
        "summary": summary,
        "elements": elements,
        "diff": diff,
        "diff_lines": len(diff),
    }
