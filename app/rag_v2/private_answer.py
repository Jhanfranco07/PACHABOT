"""Citizen-facing answer composition for the private chat.

Every displayed assertion is a validated claim bound to a literal quote. The
fixed connective texts here (headings, "no pude confirmar", abstention causes)
make no legal statement of their own. They describe what the system found or
could not verify. Contact data for municipal offices is not invented.
"""

import re

from app.rag_v2.private_citizen_generation import _terms, concepts
from app.rag_v2.private_claim_rules import REQUIRED, SCOPE_WORDS, STATEMENT_PERMISSION, STRONG_NEGATION, numbers
from app.rag_v2.private_conversation import normalize


LIST_TYPES = frozenset({"procedure", "requirements"})
LIST_HEADINGS = {"procedure": "📝 Según los documentos, el trámite tiene estos pasos:",
                 "requirements": "📋 Según los documentos, estos son los requisitos:"}
TOPIC_LABELS = {"cost": "el costo o la tasa del trámite", "requirements": "los requisitos",
                "renewal": "la renovación", "authorization": "la autorización",
                "procedure": "el procedimiento completo"}
EXAMPLE_LABEL = "💡 Ejemplo ilustrativo (no es una regla adicional):"
UNCONFIRMED_LABEL = "⚠️ Lo que no pude confirmar en los documentos:"
_NORMATIVE_SIGNALS = (REQUIRED, STATEMENT_PERMISSION, STRONG_NEGATION,
                      re.compile(r"\b(" + "|".join(SCOPE_WORDS) + r")\b"))

COVERAGE = "las ordenanzas sobre comercio ambulatorio de Pachacámac que tengo disponibles"
# Referral when the documents cannot answer. Office name and hours are
# institutional data supplied by the project owner, not ordinance content;
# no address or phone is given because none has been supplied.
OFFICE = "la Gerencia de Licencias y Desarrollo Económico de la Municipalidad de Pachacámac"
OFFICE_HOURS = "🕗 Atienden de lunes a viernes, de 8:00 a. m. a 1:00 p. m. y de 2:00 p. m. a 5:00 p. m."
REFERRAL = (f"🏛️ Para esta consulta, te recomiendo acercarte a las oficinas de {OFFICE}, donde podrán "
            f"orientarte. {OFFICE_HOURS}")
NEXT_STEP = (f"🏛️ Puedes reformular la pregunta o acercarte a las oficinas de {OFFICE} para que te orienten. "
             f"{OFFICE_HOURS}")
NO_TUPA = ("Además, no tengo entre mis documentos el TUPA de la municipalidad, por lo que no puedo "
           "indicar tasas ni costos de trámites.")
ABSTENTION_CAUSES = {
    "no_documents": f"📚 No encontré en {COVERAGE} información que responda a tu pregunta.",
    "not_direct": ("🔎 Revisé los artículos relacionados, pero no responden directamente a tu pregunta, "
                   "así que prefiero no suponer la respuesta."),
    "unverified": ("🔎 Encontré artículos relacionados, pero no pude confirmar una respuesta fiel a su texto. "
                   "Prefiero no darte información que podría ser inexacta."),
}
# A quote the model could not reproduce literally is unverifiable, not a technical fault.
UNVERIFIED_REASONS = {"paraphrase_unsupported", "citation_not_directly_relevant", "quote_not_literal"}


def unconfirmed_topics(question, answer_type, kept, dropped_by_validation):
    """Name what the question asked and the shown claims do not cover; never silent omission."""
    if not dropped_by_validation:
        return []
    asked = concepts(question) & set(TOPIC_LABELS)
    covered = set().union(*(concepts(claim.statement) | concepts(claim.quote) for claim in kept)) if kept else set()
    notes = [f"No pude confirmar en el texto lo relacionado con {TOPIC_LABELS[name]}."
             for name in sorted(asked - covered)]
    if answer_type == "procedure":
        notes.append("No pude confirmar todos los pasos; la lista puede estar incompleta.")
    elif answer_type == "requirements":
        notes.append("No pude confirmar todos los requisitos; la lista puede estar incompleta.")
    if not notes:
        notes.append("Omití una parte de la respuesta porque no pude verificarla en el texto del documento.")
    return notes


def _proper_names(text):
    names = set()
    for sentence in re.split(r"(?<=[.!?:;])\s+", text.strip()):
        for word in re.findall(r"\w+", sentence)[1:]:
            if word[:1].isupper():
                names.add(normalize(word))
    return names


def validate_example(example, kept_by_index):
    """Accept an illustrative example only if it adds no rule, number, name or scope.

    Returns (statement, None) or (None, reason). A rejected example is omitted;
    it never causes an abstention.
    """
    if example is None:
        return None, None
    bases = [kept_by_index.get(index) for index in example.based_on]
    if not bases or any(base is None for base in bases):
        return None, "example_base_not_validated"
    statement = example.statement.strip()
    base_text = " ".join(f"{base.statement} {base.quote}" for base in bases)
    base_statements = " ".join(base.statement for base in bases)
    if re.search(r"\bS\d+\b", statement, re.IGNORECASE):
        return None, "example_format"
    value, base_value = normalize(statement), normalize(base_statements)
    if any(pattern.search(value) and not pattern.search(base_value) for pattern in _NORMATIVE_SIGNALS):
        return None, "example_new_normative_signal"
    allowed = set().union(*(numbers(base.statement) | numbers(base.quote, quote_side=True) for base in bases))
    if not numbers(statement) <= allowed:
        return None, "example_new_number"
    if not _proper_names(statement) <= set(normalize(base_text).split()):
        return None, "example_new_name"
    if len(_terms(statement) & _terms(base_text)) < 2:
        return None, "example_unrelated"
    return statement, None


OPEN_QUESTION = re.compile(r"^(que|cual|cuales|como|cuando|donde|cuanto|cuanta|cuantos|cuantas|quien|"
                           r"quienes|por que|para que)\b")
LEADING_YES = re.compile(r"^S[ií]\s*[,.]\s*")


def drop_misplaced_yes(question, claims):
    """'¿Qué es…?' is not a yes/no question: a leading 'Sí,' would only confuse.

    Only the affirmative prefix is removed; a leading 'No' may carry meaning.
    """
    if not claims or not OPEN_QUESTION.search(normalize(question).lstrip("¿ ")):
        return claims
    first = claims[0]
    rest = LEADING_YES.sub("", first.statement, count=1)
    if rest == first.statement or len(rest) < 12:
        return claims
    return [first.model_copy(update={"statement": rest[:1].upper() + rest[1:]})] + list(claims[1:])


def compose(answer_type, kept, unconfirmed=(), example=None):
    """Render validated claims; list types become numbered steps."""
    statements = [claim.statement for claim in kept]
    steps = statements if answer_type in LIST_TYPES and len(statements) >= 2 else []
    if steps:
        body = LIST_HEADINGS[answer_type] + "\n" + "\n".join(f"{n}. {text}" for n, text in enumerate(steps, 1))
    else:
        body = "\n\n".join(statements)
    parts = [body]
    if unconfirmed:
        parts.append(UNCONFIRMED_LABEL + "\n" + "\n".join(f"- {note}" for note in unconfirmed))
    if example:
        parts.append(f"{EXAMPLE_LABEL} {example}")
    return "\n\n".join(parts), steps


# Project areas with no incorporated corpus. A question about them must never be
# answered with comercio ambulatorio rules, even when retrieval finds similar words.
OUT_OF_COVERAGE = re.compile(r"\blicencias? de funcionamiento\b|\banuncios?\b|\bletreros?\b|"
                             r"\bpublicidad exterior\b|\bpaneles? publicitari\w*\b|\bpredial\b|"
                             r"\barbitrios?\b|\balcabala\b")
IN_COVERAGE = re.compile(r"\bambulant\w*|\bambulatori\w*|\bvia publica\b|\bcalles?\b|\bferias?\b|"
                         r"\bespacio publico\b|\bcarretill\w*|\bsisa\b")


def outside_coverage(question):
    value = normalize(question)
    return bool(OUT_OF_COVERAGE.search(value)) and not IN_COVERAGE.search(value)


def citizen_abstention(reason, question, retrieval_status=None):
    """Cause-specific abstention text and its cause code."""
    if reason in UNVERIFIED_REASONS:
        cause = "unverified"
    elif reason == "insufficient_evidence" and retrieval_status == "ok":
        cause = "not_direct"
    else:
        cause = "no_documents"
    message = ABSTENTION_CAUSES[cause]
    if "cost" in concepts(question):
        message += " " + NO_TUPA
    return cause, message + " " + (REFERRAL if cause == "no_documents" else NEXT_STEP)
