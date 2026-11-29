"""Stage 7 only: independent token-aware candidates, never legacy chunk reuse.

Pure functions over cleaned source text. No embeddings, DB, writes or approval.
"""
from dataclasses import asdict, dataclass
from functools import lru_cache
from hashlib import sha256
import json
import re

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
import tiktoken

from app.documents.cleaner import clean_legal_document
from app.documents.consolidator import ACTION_HEADER_PATTERN, MODIFICATION_RULES, article_status_map
from app.services.document_service import DOCUMENT_TITLES
from app.utils.chunking import ARTICLE_HEADER_PATTERN, TITLE_PATTERN
from app.utils.text_cleaner import normalize_for_search

COMMERCE_KEYS = tuple(DOCUMENT_TITLES)
POLICY = "etapa7-v1"


@lru_cache(maxsize=1)
def tokenizer():
    return tiktoken.get_encoding("cl100k_base")


def token_count(text):
    return len(tokenizer().encode(text, disallowed_special=()))


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class LegalUnit:
    source_key: str
    start: int
    end: int
    text: str
    kind: str
    article: str
    section: str
    provision: str = ""


def legal_units(key, text):
    """Segment source spans, never consolidated assumptions or cross-article buffers."""
    if key not in COMMERCE_KEYS:
        raise ValueError("Only the audited comercio ambulatorio corpus is supported")
    points = {0: ("preamble", "", "PREAMBULO", "")}
    if key == "ordenanza_227_2019":
        rules = {normalize_for_search(r.modifying_provision): r for r in MODIFICATION_RULES}
        for match in ACTION_HEADER_PATTERN.finditer(text):
            provision = "Articulo " + match.group(1)
            rule = rules.get(normalize_for_search(provision))
            points[match.start()] = ("amending_provision", rule.target_article if rule else "",
                                      "MODIFICATORIA", rule.modifying_provision if rule else provision)
    elif key == "ordenanza_108_2012":
        section = "PREAMBULO"
        offset = 0
        for line in text.splitlines(keepends=True):
            stripped = line.strip()
            title = TITLE_PATTERN.match(stripped)
            article = ARTICLE_HEADER_PATTERN.match(stripped)
            if title or stripped.startswith("DISPOSICIONES "):
                section = stripped
                points[offset] = ("section_context", "", section, "")
            elif article and article.group(1):
                points[offset] = ("article", article.group(1).upper(), section, "")
            offset += len(line)
    else:
        # Only the guide's decorated top-level headings; never its numbered lists.
        for match in re.finditer(r"(?m)^([0-9]+\. [^\n]+)\n={5,}[^\n]*", text):
            points[match.start()] = ("derived_explanation", "", match.group(1), "")
    ordered = sorted(points)
    return [LegalUnit(key, start, ordered[i+1] if i+1 < len(ordered) else len(text),
                      text[start:ordered[i+1] if i+1 < len(ordered) else len(text)], *points[start])
            for i, start in enumerate(ordered) if text[start:(ordered[i+1] if i+1 < len(ordered) else len(text))].strip()]


def unit_issues(unit):
    issues = []
    if unit.kind in {"preamble", "section_context"}:
        issues.append("non_operative_context")
    if unit.source_key.startswith("base_"):
        issues.append("derived_explanation_needs_primary_alignment")
    if re.search(r"\.{3}|\u2026", unit.text):
        issues.append("ellipsis_in_available_source")
    if unit.source_key == "ordenanza_227_2019" and unit.article == "57":
        issues.append("truncated_article_57")
    if unit.source_key == "ordenanza_227_2019" and unit.article == "23":
        issues.append("declared_23_5_not_present_as_numbered_text")
    if unit.source_key == "ordenanza_108_2012" and unit.article == "39":
        issues.append("renewal_conflict_requires_legal_review")
    status = article_status_map(unit.source_key).get(unit.article, {})
    if status.get("vigencia") in {"historico", "derogado", "modificado"}:
        issues.append("historical_or_amended_source_version")
    return issues


def prepare_candidates(raw_sources, *, max_tokens=512, overlap_tokens=32,
                       unit_builder=None, policy=POLICY, chunk_prefix="rag-v2-audit7"):
    if type(max_tokens) is not int or not 128 <= max_tokens <= 1024:
        raise ValueError("Candidate token limit must be between 128 and 1024")
    if type(overlap_tokens) is not int or not 0 <= overlap_tokens < max_tokens // 4:
        raise ValueError("Invalid token overlap")
    documents, unit_manifest, cleaned = [], [], {}
    for key in sorted(raw_sources):
        if key not in COMMERCE_KEYS:
            raise ValueError("Unexpected source: review its provenance before adding it")
        raw = raw_sources[key]
        text = clean_legal_document(raw)
        cleaned[key] = text
        for unit in (unit_builder or legal_units)(key, text):
            issues = unit_issues(unit)
            parent_id = digest(json.dumps([key, unit.kind, unit.article, unit.section, digest(unit.text)], ensure_ascii=False))
            header = (f"Fuente: {DOCUMENT_TITLES[key]}\nSeccion: {unit.section}\n"
                      f"Articulo objetivo: {unit.article or 'no asignado'}\n"
                      f"Disposicion fuente: {unit.provision or 'texto original'}\n\n")
            body_limit = max_tokens - token_count(header) - 4
            if body_limit <= overlap_tokens:
                raise ValueError("Source header exceeds the candidate token budget")
            splitter = RecursiveCharacterTextSplitter(
                chunk_size=body_limit, chunk_overlap=overlap_tokens,
                length_function=token_count, separators=["\n\n", "\n", ". ", "; ", " ", ""],
                keep_separator=True, strip_whitespace=False,
            )
            pieces = splitter.split_text(unit.text)
            previous_start = -1
            status = article_status_map(key).get(unit.article, {})
            rules = [asdict(r) for r in MODIFICATION_RULES
                     if r.target_article == unit.article or (unit.article == "17" and r.target_article == "17.4")]
            for index, piece in enumerate(pieces):
                local_start = unit.text.find(piece, previous_start + 1)
                if local_start < 0:
                    raise ValueError("Splitter lost exact source alignment")
                previous_start = local_start
                page = header + piece
                if token_count(page) > max_tokens:
                    raise ValueError("Candidate exceeds token budget")
                identity = digest(json.dumps([policy, parent_id, index, digest(piece), max_tokens, overlap_tokens]))
                cid = f"{chunk_prefix}:{key}:{identity[:24]}"
                decision = "review_before_reuse"
                if any(i in issues for i in ["non_operative_context", "ellipsis_in_available_source",
                           "truncated_article_57", "declared_23_5_not_present_as_numbered_text"]):
                    decision = "reject_for_initial_embedding"
                elif "historical_or_amended_source_version" in issues:
                    decision = "archive_historical"
                elif key.startswith("base_"):
                    decision = "hold_derived_explanation"
                metadata = dict(
                    source_key=key, source_chunk_id=cid, parent_id=parent_id,
                    source_path=f"data/raw/{key}.txt", source_title=DOCUMENT_TITLES[key],
                    source_text_sha256=digest(raw), cleaned_text_sha256=digest(text),
                    content_sha256=digest(page), body_sha256=digest(piece),
                    source_start=unit.start+local_start, source_end=unit.start+local_start+len(piece),
                    body_offset=len(header), unit_start=unit.start, unit_end=unit.end,
                    unit_kind=unit.kind, article_label=unit.article, section_title=unit.section,
                    source_provision=unit.provision, part_index=index+1, part_count=len(pieces),
                    parent_required_for_legal_answer=len(pieces)>1,
                    source_trace=[DOCUMENT_TITLES[key], f"data/raw/{key}.txt"],
                    modification_rules=rules, modificado_por=status.get("modificado_por", ""),
                    legacy_validity=status.get("vigencia", "not_verified"),
                    knowledge_layer="derived_explanation" if key.startswith("base_") else "normative_source",
                    tipo_contenido=unit.kind, token_count=token_count(page),
                    prioridad_retrieval=0,
                    issues=issues, technical_decision=decision,
                    validity_status="pending_review", legal_review_status="pending_review",
                    requires_review=True, excluded=True, exclude_from_retrieval=True,
                    ready_for_embedding=False, splitter="LangChain RecursiveCharacterTextSplitter",
                    policy=policy, token_limit=max_tokens, overlap_tokens=overlap_tokens,
                )
                documents.append(Document(id=cid, page_content=page, metadata=metadata))
            unit_manifest.append({"parent_id": parent_id, "source_key": key, "article_label": unit.article,
                "kind": unit.kind, "start": unit.start, "end": unit.end,
                "body_tokens": token_count(unit.text), "parts": len(pieces), "issues": issues})
    # Deduplicate identical source units/parts only with all positional provenance retained.
    unique = {}
    for doc in documents:
        if doc.id in unique:
            target = unique[doc.id]
            target.metadata.setdefault("additional_source_spans", []).append(
                [doc.metadata["source_start"], doc.metadata["source_end"]])
        else:
            unique[doc.id] = doc
    grouped = {}
    for doc in unique.values():
        grouped.setdefault(doc.metadata["parent_id"], []).append(doc)
    for parts in grouped.values():
        parts.sort(key=lambda d:d.metadata["part_index"])
        for i, doc in enumerate(parts):
            doc.metadata["previous_chunk_id"] = parts[i-1].id if i else None
            doc.metadata["next_chunk_id"] = parts[i+1].id if i+1 < len(parts) else None
    return list(unique.values()), unit_manifest, cleaned
