"""Plantillas de estructura narrativa para yWriter y Trelby.

Ni yWriter ni Trelby traen plantillas de estructura: las dos aplicaciones
guardan el guion, no el metodo. Este modulo define un pequeno catalogo de
esquemas (actos, beat sheet, historia corta) como datos puros, y cada
servidor MCP los aplica con su propio formato:

  * yWriter: un capitulo por acto y una escena por beat, con el objetivo,
    el conflicto y el desenlace en los campos que la aplicacion ya entiende
    (<Goal>, <Conflict>, <Outcome>).
  * Trelby: un salto de acto por capitulo y una escena por beat, con los
    datos del beat en una nota (las notas no salen al imprimir el guion).

Las plantillas son un andamiaje de trabajo: describen el esqueleto de la
historia, no el contenido. Quien escribe sustituye los titulos por los
encabezados reales y desarrolla cada escena.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class TemplateScene:
    """Un beat de la plantilla: una escena con su intencion narrativa."""

    title: str
    goal: str = ""
    conflict: str = ""
    outcome: str = ""


@dataclass(frozen=True)
class TemplateChapter:
    """Un capitulo de la plantilla (un acto, o un bloque de beats)."""

    title: str
    desc: str = ""
    scenes: tuple[TemplateScene, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Template:
    """Una plantilla completa."""

    name: str
    title: str
    description: str
    chapters: tuple[TemplateChapter, ...] = field(default_factory=tuple)

    @property
    def scene_count(self) -> int:
        return sum(len(chapter.scenes) for chapter in self.chapters)

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "chapters": len(self.chapters),
            "scenes": self.scene_count,
            "outline": [
                {
                    "chapter": chapter.title,
                    "desc": chapter.desc,
                    "scenes": [
                        {
                            "title": scene.title,
                            "goal": scene.goal,
                            "conflict": scene.conflict,
                            "outcome": scene.outcome,
                        }
                        for scene in chapter.scenes
                    ],
                }
                for chapter in self.chapters
            ],
        }


TRES_ACTOS = Template(
    name="tres_actos",
    title="Estructura en tres actos",
    description=(
        "La estructura clasica de tres actos: plantamiento, desarrollo y "
        "desenlace, con los puntos de giro habituales en cada acto."
    ),
    chapters=(
        TemplateChapter(
            title="Acto I - Plantamiento",
            desc="El mundo del protagonista y el incidente que lo saca de su zona segura.",
            scenes=(
                TemplateScene(
                    title="1.1 Situacion inicial",
                    goal="Enseñar la vida normal del protagonista y lo que quiere.",
                    conflict="Algo en esa vida no encaja del todo.",
                    outcome="El publico se familiariza con el mundo y con la carencia.",
                ),
                TemplateScene(
                    title="1.2 Catalizador",
                    goal="Provocar el incidente que rompe el equilibrio.",
                    conflict="El protagonista no puede seguir igual.",
                    outcome=" Decide que tiene que actuar.",
                ),
                TemplateScene(
                    title="1.3 Primer punto de giro",
                    goal="Cerrar la puerta de vuelta.",
                    conflict="El camino facil se cierra.",
                    outcome="Entra en el conflicto principal.",
                ),
            ),
        ),
        TemplateChapter(
            title="Acto II - Desarrollo",
            desc="La prueba central y los obstaculos que la complican.",
            scenes=(
                TemplateScene(
                    title="2.1 Primer intento",
                    goal="Probar la primera solucion y descubrir que no basta.",
                    conflict="El antagonista responde mejor de lo esperado.",
                    outcome="La situacion se complica.",
                ),
                TemplateScene(
                    title="2.2 Punto medio",
                    goal="Dar una victoria falsa que reencare el problema.",
                    conflict="La apparent solution se vuelve un problema.",
                    outcome="El protagonista entiende el coste real.",
                ),
                TemplateScene(
                    title="2.3 Segundo punto de giro",
                    goal="Poner las pruebas al maximo.",
                    conflict="Todo lo que risked el protagonista esta en juego.",
                    outcome="Se prepara la caida del acto III.",
                ),
            ),
        ),
        TemplateChapter(
            title="Acto III - Desenlace",
            desc="La crisis final, la decision y el nuevo equilibrio.",
            scenes=(
                TemplateScene(
                    title="3.1 Todo esta perdido",
                    goal="Dejar al protagonista sin salida.",
                    conflict="La perdida de lo que le importaba.",
                    outcome="Se rinde y acepta la derrota.",
                ),
                TemplateScene(
                    title="3.2 Climax",
                    goal="Forzar la eleccion definitiva.",
                    conflict="El antagonista y el protagonista se enfrentan.",
                    outcome="El protagonista elige y actua.",
                ),
                TemplateScene(
                    title="3.3 Resolucion",
                    goal="Mostrar las consecuencias.",
                    conflict="El mundo nuevo no es el que el protagonista queria.",
                    outcome="Se cierra el arco y se deja abierta la vida que sigue.",
                ),
            ),
        ),
    ),
)


BEAT_SHEET = Template(
    name="beat_sheet",
    title="Beat sheet (quince beats)",
    description=(
        "Los quince beats del metodo de Blake Snyder, agrupados en tres "
        "actos: los cinco primeros montan, los cinco centrales desarrollan "
        "y los cinco ultimos resuelven."
    ),
    chapters=(
        TemplateChapter(
            title="Acto I - Montaje",
            desc="Se presenta el mundo y se desata el detonante.",
            scenes=(
                TemplateScene(
                    title="1 Imagen inicial",
                    goal="Mostrar la vida del protagonista antes de que nada cambie.",
                    conflict="El mundo es pequeno y comodo, pero incompleto.",
                    outcome="El publico sabe donde estamos y con quien.",
                ),
                TemplateScene(
                    title="2 Tema enunciado",
                    goal="Enunciar la pregunta central de la historia.",
                    conflict="El tema choca con la forma de vida del personaje.",
                    outcome="El tema queda planteado.",
                ),
                TemplateScene(
                    title="3 Preparacion",
                    goal="Ensamblar el mundo y los personajes que lo sostienen.",
                    conflict="Falta la pieza que mueve la historia.",
                    outcome="Todo lo necesario esta listo para detonarse.",
                ),
                TemplateScene(
                    title="4 Catalizador",
                    goal="Romper la rutina del protagonista.",
                    conflict="Lo que ocurre no se puede deshacer.",
                    outcome="El mundo del protagonista empieza a cambiar.",
                ),
                TemplateScene(
                    title="5 Debate",
                    goal="Mostrar por que el protagonista duda.",
                    conflict="Quedarse en casa es mas comodo que cambiar.",
                    outcome="Se decide entrar en conflicto.",
                ),
            ),
        ),
        TemplateChapter(
            title="Acto II - Desarrollo",
            desc="El mundo nuevo, la prueba y el punto medio.",
            scenes=(
                TemplateScene(
                    title="6 Entro en el mundo II",
                    goal="Mostrar las reglas del mundo nuevo.",
                    conflict="Las reglas no favorecen al protagonista.",
                    outcome="El antagonista empieza a ganar.",
                ),
                TemplateScene(
                    title="7 Historia B",
                    goal="Encender el vinculo emocional que sostiene el relato.",
                    conflict="La relacion se interpone con el objetivo.",
                    outcome="Hay algo por lo que luchar aparte del objetivo.",
                ),
                TemplateScene(
                    title="8 Diversion y juegos",
                    goal="Disfrutar del contraste con el mundo del acto I.",
                    conflict="El antagonista se prepara en segundo plano.",
                    outcome="El protagonista sigue creyendo que va bien.",
                ),
                TemplateScene(
                    title="9 Punto medio",
                    goal="Dar una victoria falsa que revele la verdad.",
                    conflict="La victoria es una trampa.",
                    outcome="El protagonista pierde la ilusion y sube su nivel.",
                ),
                TemplateScene(
                    title="10 Los malos se acercan",
                    goal="Preparar el golpe final del antagonista.",
                    conflict="El plan del protagonista se queda corto.",
                    outcome="La victoria se convierte en derrota.",
                ),
            ),
        ),
        TemplateChapter(
            title="Acto III - Resolucion",
            desc="La crisis, el giro final y el nuevo mundo.",
            scenes=(
                TemplateScene(
                    title="11 Todo esta perdido",
                    goal="Destruir lo que el protagonista queria.",
                    conflict="La perdida es real y duele.",
                    outcome="El protagonista se queda sin nada.",
                ),
                TemplateScene(
                    title="12 Noche oscura del alma",
                    goal="Reflexionar sobre lo perdido.",
                    conflict="Volver atrás seria traicionar a los demas.",
                    outcome="Se toma una decision painful.",
                ),
                TemplateScene(
                    title="13 Entro en el mundo III",
                    goal="Aplicar la decision con una tactica nueva.",
                    conflict="El antagonista tiene la ventaja final.",
                    outcome=(
                        "El enfrentamiento final cambia de reglas: el antagonista "
                        "pierde su ventaja."
                    ),
                ),
                TemplateScene(
                    title="14 Final",
                    goal="Resolver el conflicto principal.",
                    conflict="El protagonista usa lo que aprendio.",
                    outcome="El antagonista cae y el protagonista paga su precio.",
                ),
                TemplateScene(
                    title="15 Imagen final",
                    goal="Cerrar el arco del protagonista.",
                    conflict="El mundo es el mismo, el protagonista no.",
                    outcome="Se cierra el circulo.",
                ),
            ),
        ),
    ),
)


HISTORIA_CORTA = Template(
    name="historia_corta",
    title="Historia corta en cinco escenas",
    description=(
        "Un esqueleto breve para relato corto: planteamiento, complicacion, "
        "climax, resolucion y coda."
    ),
    chapters=(
        TemplateChapter(
            title="Historia corta",
            desc="Cinco escenas: lo justo para que la historia tenga forma.",
            scenes=(
                TemplateScene(
                    title="1 Planteamiento",
                    goal="Presentar al protagonista y su mundo.",
                    conflict="Falta algo: la situacion no esta resuelta.",
                    outcome="El lector sabe que se busca algo.",
                ),
                TemplateScene(
                    title="2 Complicacion",
                    goal="Anadir el obstaculo que impide resolverlo.",
                    conflict="El camino comodo se cierra.",
                    outcome="El protagonista tiene que buscar otra via.",
                ),
                TemplateScene(
                    title="3 Climax",
                    goal="Poner a prueba lo que el protagonista quiere.",
                    conflict="Todo esta en juego.",
                    outcome="Se decide con una accion.",
                ),
                TemplateScene(
                    title="4 Resolucion",
                    goal="Mostrar el resultado de la decision.",
                    conflict="El mundo no vuelve a estar como antes.",
                    outcome="La historia cierra.",
                ),
                TemplateScene(
                    title="5 Coda",
                    goal="Dar el ultimo toque y dejar el eco.",
                    conflict="Lo que se gana no compensa del todo.",
                    outcome="El lector se queda con la sensacion correcta.",
                ),
            ),
        ),
    ),
)


TEMPLATES = {
    template.name: template
    for template in (TRES_ACTOS, BEAT_SHEET, HISTORIA_CORTA)
}


def template_names() -> list[str]:
    """Nombres de las plantillas disponibles."""
    return sorted(TEMPLATES)


def get_template(name: str) -> Template:
    """Devuelve la plantilla pedida por nombre.

    Lanza ValueError si no existe, con la lista de nombres disponibles.
    """
    key = str(name).strip().lower()
    if key not in TEMPLATES:
        raise ValueError(
            f"Plantilla desconocida: {name!r}. Disponibles: "
            + ", ".join(template_names())
        )
    return TEMPLATES[key]


def describe_templates() -> list[dict]:
    """Resumen de todas las plantillas (para listarlas desde el MCP)."""
    return [TEMPLATES[name].as_dict() for name in template_names()]
