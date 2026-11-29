"""Deterministic, bidirectional checks between a citizen statement and its literal quote.

Private web chat only. These are conservative technical guards, not a legal
entailment verdict: they reject statements whose negation, modality, conditions,
numbers or scope visibly diverge from the quoted passage, in either direction.
Nothing here decides validity, conflicts between ordinances or legal meaning
beyond the quoted words; that remains human review.
"""

import re
from decimal import Decimal, InvalidOperation
from math import ceil

from app.rag_v2.private_conversation import normalize


_NEG_WORDS = r"no|nunca|jamas|ningun|ninguna|ninguno|nadie|ni|tampoco"
# Statement side: any marker that expresses a negative meaning.
NEGATION = re.compile(rf"\b({_NEG_WORDS}|sin|prohib\w*|imped\w*|impid\w*)\b")
# Quote side: a negation that can invert a paraphrase when omitted.
STRONG_NEGATION = re.compile(rf"\b({_NEG_WORDS}|prohib\w*|imped\w*|impid\w*)\b")
_PERMISSION_VERB = r"pod\w*|pued\w*|permit\w*|faculta\w*|autoriza|autorizan|autorizara|autorizaran"
# Granting verbs ("otorga") describe the municipality, not a citizen permission;
# they only mark prohibitions ("no se otorgará").
PROHIBITED_SPAN = re.compile(rf"\b({_NEG_WORDS})\b(?:\s+\w+){{0,3}}?\s+({_PERMISSION_VERB}|otorg\w*|derecho)\b"
                             r"|\bprohib\w*\b")
STATEMENT_PERMISSION = re.compile(r"\b(pued\w*|pod\w*|permit\w*|faculta\w*)\b|\btienes? derecho\b")
QUOTE_PERMISSION = re.compile(rf"\b({_PERMISSION_VERB}|autorizad\w*|renovables?|prorrogables?|"
                              r"transferibles?|ampliables?)\b|\btienen? derecho\b|\bderecho a\b")
_REQUIRED = (r"\b(deb(?!id)\w*|necesit\w*|requier\w*|obligator\w*|obligad\w*|obligacion\w*|exig\w*|"
             r"necesari\w*|indispensable\w*)\b|\btienes? que\b|\btienen que\b|\bhay que\b|\bse requiere\b")
REQUIRED = re.compile(_REQUIRED)
NEGATIVE_CONSTRAINT = re.compile(r"\b(sin|salvo|excepto|solo|solamente|unicamente|exclusivamente)\b")
RESTRICTIVE = re.compile(_REQUIRED + r"|\b(solo|solamente|unicamente|exclusivamente|salvo|excepto|"
                         r"previa\w*|previo|siempre que)\b")
EXEMPTION_CLAIM = re.compile(rf"\b({_NEG_WORDS})\b(?:\s+\w+){{0,2}}?\s+(deb(?!id)\w*|necesit\w*|requier\w*|"
                             r"obligator\w*|obligad\w*|exig\w*|es necesari\w*|es obligatori\w*|hace falta|"
                             r"tienes? que|hay que)\b")
QUOTE_EXEMPTION = re.compile(rf"\b({_NEG_WORDS})\b(?:\s+\w+){{0,3}}?\s+(es necesari\w*|es obligatori\w*|"
                             r"necesit\w*|requier\w*|exig\w*|obligad\w*|deb\w*)|\bexoner\w*|\bexent\w*|\bdispens\w*")
CONDITION = re.compile(r"\b(si|cuando|salvo|excepto|excepcion|solo|solamente|unicamente|exclusivamente|"
                       r"previa\w*|previo|mientras|condicion\w*)\b|\bsiempre (que|y cuando)\b|"
                       r"\ba solicitud\b|\ben caso\b|\bsujet\w+ a\b")
STATEMENT_CONDITION = re.compile(CONDITION.pattern + r"|\b(antes|despues|luego|tras)\b|\blo solicit\w*|"
                                 r"\bpid\w*|\bsolicit\w+ la renovacion\b")
SCOPE_WORDS = (r"automatic\w*", r"gratuit\w*", r"gratis", r"cualquier\w*", r"sin costo", r"sin pago\w*")
INFINITIVE = re.compile(r"\b(\w{2,}(?:ar|er|ir))(?:se|te|lo|la|los|las|me|nos)?\b")
_NUMBER_WORDS = {"dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
                 "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14,
                 "quince": 15, "dieciseis": 16, "veinte": 20, "treinta": 30, "cuarenta": 40,
                 "cincuenta": 50, "sesenta": 60, "noventa": 90, "cien": 100, "ciento": 100}
_QUOTE_ONLY_NUMBER_WORDS = {"un": 1, "uno": 1, "una": 1}
_STOP = {"para", "como", "sobre", "desde", "entre", "este", "esta", "estos", "estas", "tiene", "puede",
         "debe", "segun", "municipal", "municipalidad", "cada", "donde", "cuando", "tambien"}


class ClaimRuleError(ValueError):
    def __init__(self, detail):
        self.detail = detail
        super().__init__(detail)


def numbers(text, *, quote_side=False):
    """Numeric values with format normalized: 01 → 1, 50.00 → 50, quince → 15."""
    values = set()
    for token in re.findall(r"\d+(?:[.,]\d+)*", text):
        if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", token):
            token = token.replace(",", "")
        elif "," in token and "." not in token:
            token = token.replace(",", ".")
        elif token.count(".") > 1:
            token = token.replace(".", "")
        try:
            values.add(Decimal(token).normalize())
        except InvalidOperation:
            continue
    words = {**_NUMBER_WORDS, **(_QUOTE_ONLY_NUMBER_WORDS if quote_side else {})}
    values.update(Decimal(words[word]) for word in normalize(text).split() if word in words)
    return values


def _stems(value):
    return {word[:5] for word in normalize(value).split() if len(word) > 3 and word not in _STOP}


def _clauses(quote):
    """Sentence-level clauses; list items keep the header that governs them (text before ':')."""
    parts = re.split(r"((?<!\d)[.;:](?!\d)|\n)", quote)
    clauses, header = [], ""
    for index in range(0, len(parts), 2):
        text = parts[index].strip()
        separator = parts[index + 1] if index + 1 < len(parts) else ""
        if not text:
            continue
        clauses.append(f"{header} {text}".strip())
        if separator == ":":
            header = text
    return clauses or [quote]


def governing_text(statement, quote):
    """Normalized quote clauses the statement paraphrases (ties and near ties)."""
    wanted = _stems(statement)
    scored = [(len(wanted & _stems(clause)), clause) for clause in _clauses(quote)]
    best = max(score for score, _ in scored)
    if best == 0:
        return normalize(quote)
    floor = max(1, ceil(best * 0.6))
    return " ".join(normalize(clause) for score, clause in scored if score >= floor)


def _outside(pattern, text, spans):
    return any(not any(start <= match.start() < end for start, end in spans)
               for match in pattern.finditer(text))


def _verb_after(pattern, text):
    """First infinitive following a modal marker: 'debes presentar' → 'presentar'."""
    for match in pattern.finditer(text):
        tail = text[match.end():].split()[:4]
        for word in tail:
            found = INFINITIVE.fullmatch(word)
            if found and found.group(1) not in {"ser", "estar", "haber"}:
                return found.group(1)
    return None


def _future(verb, text):
    return bool(verb) and re.search(rf"\b{re.escape(verb)}(a|an|as)\b", text) is not None


def check_claim(statement, quote):
    """Raise ClaimRuleError(detail) when meaning visibly diverges from the quote."""
    said = normalize(statement)
    whole = normalize(quote)
    governed = governing_text(statement, quote)

    # Polarity, statement → quote: a negation needs a negation in the source.
    if NEGATION.search(said) and not NEGATION.search(whole):
        raise ClaimRuleError("polarity")
    # Polarity, quote → statement: a governing negation may not silently disappear.
    if STRONG_NEGATION.search(governed) and not (NEGATION.search(said) or RESTRICTIVE.search(said)):
        raise ClaimRuleError("polarity")

    # Exemption ("no necesitas…") needs an explicit exemption, not a prohibition.
    if EXEMPTION_CLAIM.search(said) and not QUOTE_EXEMPTION.search(whole):
        raise ClaimRuleError("modality")

    # Obligation needs a basis bound to the same action, an explicit duty or a
    # negative constraint ("no podrá … sin …", "solo …").
    if REQUIRED.search(said) and not EXEMPTION_CLAIM.search(said):
        verb = _verb_after(REQUIRED, said)
        basis = (REQUIRED.search(governed)
                 or (STRONG_NEGATION.search(governed) and NEGATIVE_CONSTRAINT.search(governed))
                 or re.search(r"\b(solo|solamente|unicamente|exclusivamente)\b", governed)
                 or _future(verb, governed)
                 or (verb is None and re.search(r"\brequisit\w*", governed)))
        if not basis:
            raise ClaimRuleError("modality")

    # Permission needs a permission basis that is not itself part of a prohibition.
    statement_prohibitions = [match.span() for match in PROHIBITED_SPAN.finditer(said)]
    if _outside(STATEMENT_PERMISSION, said, statement_prohibitions):
        verb = _verb_after(STATEMENT_PERMISSION, said)
        duty = REQUIRED.search(governed)
        if _future(verb, governed) or (duty and verb and re.search(
                rf"{re.escape(duty.group(0))}(?:\s+\w+){{0,2}}?\s+{re.escape(verb)}\b", governed)):
            raise ClaimRuleError("modality")  # An obligation was downgraded to an option.
        quote_prohibitions = [match.span() for match in PROHIBITED_SPAN.finditer(governed)]
        if not _outside(QUOTE_PERMISSION, governed, quote_prohibitions):
            raise ClaimRuleError("permission_scope")
        if (re.search(r"\bautorizad\w*\b", whole)
                and not re.search(r"\b(autoriz\w*|permiso|si|cuando)\b", said)):
            raise ClaimRuleError("permission_scope")

    # Conditions, exceptions and restrictions of the governing clause must survive.
    if CONDITION.search(governed) and not STATEMENT_CONDITION.search(said):
        raise ClaimRuleError("condition_omitted")

    # Absolute or gratuitous scope must be literal in the source.
    for pattern in SCOPE_WORDS:
        if re.search(rf"\b{pattern}\b", said) and not re.search(rf"\b{pattern}\b", whole):
            raise ClaimRuleError("scope_expanded")
