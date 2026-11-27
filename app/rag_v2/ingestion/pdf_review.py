"""Stage 7.3: local PDF evidence and selective LangChain revision, never ingestion.

Reviewed transcriptions are explicit inputs, not an OCR-based legal repair rule.
The prior package and every unaffected candidate remain immutable.
"""
from collections import Counter
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import re

from app.documents.cleaner import clean_legal_document
from app.rag_v2.ingestion.candidates import prepare_candidates, token_count
from app.rag_v2.ingestion.review_manifest import (
    TECH_VALID, canonical, digest, file_hash, protected_audit, repaired_units,
    verify_bundle,
)

POLICY = "etapa7.3-pdf-v1"
BASELINE = "data/rag_v2_candidates/etapa7_1/v1-8b3c5c746c0add0d"
RECIPE = "docs/rag_v2/etapa7_3_corrections.json"
KEY = "ordenanza_227_2019"
AFFECTED = {"2", "5", "43", "57"}
OUTPUT = Path("data/rag_v2_candidates/etapa7_3")
FILE_NAMES = {"candidates.jsonl", "review_manifest.json", "review_template.jsonl",
              "summary.json", "corrected_units.json", "pdf_inventory.json", "checksums.json"}


def pdf_inventory(root, recipe):
    # Optional dependency for this local review only; no import in legacy runtime.
    import pymupdf

    result = {}
    for key, source in recipe["pdfs"].items():
        path = Path(root) / source["path"]
        if path.is_symlink() or not path.resolve().is_relative_to((Path(root) / "data/raw").resolve()):
            raise ValueError("PDF must be a regular source within data/raw")
        if file_hash(path) != source["sha256"]:
            raise ValueError("PDF differs from the visually reviewed source")
        with pymupdf.open(path) as pdf:
            if pdf.needs_pass or len(pdf) != source["pages"]:
                raise ValueError("PDF page count/encryption differs from reviewed source")
            pages = []
            for index, page in enumerate(pdf):
                text = page.get_text(sort=True)
                pages.append({"page": index + 1, "width": round(page.rect.width, 3),
                              "height": round(page.rect.height, 3),
                              "embedded_text_characters": len(text),
                              "embedded_text_sha256": digest(text)})
            result[key] = {**source, "page_number_basis": "physical_1_based",
                           "extractor": "PyMuPDF", "extractor_version": pymupdf.VersionBind,
                           "official_authenticity_verified": False,
                           "text_layer_is_not_visual_proof": True, "page_inventory": pages}
        if file_hash(path) != source["sha256"]:
            raise ValueError("PDF changed during inspection")
    return result


def evidence_records(recipe, inventory):
    records = {}
    for eid, item in recipe["evidence"].items():
        pdf = inventory[item["source_key"]]
        if not item["pages"] or any(type(p) is not int or not 1 <= p <= pdf["pages"] for p in item["pages"]):
            raise ValueError("Invalid physical PDF page reference")
        records[eid] = {**item, "evidence_id": eid, "path": pdf["path"],
                        "file_sha256": pdf["sha256"], "page_number_basis": "physical_1_based",
                        "method": "visual_pdf_cotejo_manual_transcription",
                        "legal_approval": False, "record_sha256": digest(canonical(item))}
    return records


def corrected_text(unit, recipe):
    if unit.article == "57":
        items = recipe["article_57"]["items"]
        if len(items) != 12 or any(not isinstance(s, str) or not s.strip() for s in items):
            raise ValueError("Reviewed article 57 must contain twelve literal items")
        marker = "Artículo 57. Obligaciones y Prohibiciones del comerciante ambulante autorizado y feriantes autorizados."
        if unit.text.count(marker) != 1 or not unit.text.rstrip().endswith("por ..."):
            raise ValueError("Article 57 baseline no longer matches reviewed truncation")
        text = unit.text[:unit.text.index(marker)] + marker + "\n"
        text += "\n".join(f"{i}. {item}" for i, item in enumerate(items, 1))
        return text, recipe["article_57"]["evidence_ids"]
    patches = [p for p in recipe["patches"] if p["article"] == unit.article]
    if len(patches) != 1:
        raise ValueError("Expected exactly one reviewed patch for each affected article")
    patch = patches[0]
    if unit.text.count(patch["before"]) != 1:
        raise ValueError("Patch does not match the exact prior source")
    return unit.text.replace(patch["before"], patch["after"]), patch["evidence_ids"]


def regenerate_unit(unit, recipe, prior_docs, prior_entries, document_id, raw_hash):
    text, evidence_ids = corrected_text(unit, recipe)
    # Use the existing LangChain pipeline only on this corrected legal parent.
    text = clean_legal_document(text)
    revised = replace(unit, start=0, end=len(text), text=text)
    docs, _, cleaned = prepare_candidates(
        {KEY: text}, unit_builder=lambda key, value: [revised],
        policy=POLICY, chunk_prefix="rag-v2-review73",
    )
    if cleaned[KEY] != text or re.search(r"\.{3}|\u2026", text):
        raise ValueError("Corrected unit still has unreviewed normalization or ellipsis")
    predecessors = [d["id"] for d in prior_docs if d["metadata"]["parent_id"] == prior_entries[0]["parent_id"]]
    if not predecessors:
        raise ValueError("Corrected parent has no predecessor candidates")
    # References are relative to this immutable bundle, not to legacy cleaned.
    pointer = f"/{unit.article}/text"
    record = {"article": unit.article, "text": text, "text_sha256": digest(text),
              "evidence_ids": evidence_ids,
              "original_cleaned_path": f"data/cleaned/{KEY}.cleaned.txt",
              "original_start": unit.start, "original_end": unit.end,
              "original_excerpt_sha256": digest(unit.text),
              "previous_chunk_ids": predecessors,
              "previous_parent_id": prior_entries[0]["parent_id"]}
    if unit.article == "57":
        # Exact spans preserve which text comes from each side of the page break.
        split = text.index("7. " + recipe["article_57"]["items"][6])
        record["page_spans"] = [{"page": 14, "start": 0, "end": split},
                                {"page": 15, "start": split, "end": len(text)}]
    pages = sorted({p for eid in evidence_ids for p in recipe["evidence"][eid]["pages"]})
    entries, serialized = [], []
    mask = bytearray(len(text))
    for doc in docs:
        m = doc.metadata
        start, end = m["source_start"], m["source_end"]
        if doc.page_content[m["body_offset"]:] != text[start:end]:
            raise ValueError("Corrected candidate does not match the reviewed text")
        mask[start:end] = b"\x01" * (end - start)
        # Stage 7's generic detector unconditionally flags article 57; it must
        # remain untouched for older bundles. Only this proven repair clears it.
        m["issues"] = [i for i in m["issues"] if i not in
                       {"truncated_article_57", "ellipsis_in_available_source"}]
        chunk_pages = pages
        if unit.article == "57":
            chunk_pages = [s["page"] for s in record["page_spans"] if start < s["end"] and end > s["start"]]
        m.update(document_id=document_id, source_path="artifact:corrected_units.json",
                 source_json_pointer=pointer, source_file_sha256=raw_hash,
                 original_source_path=f"data/raw/{KEY}.txt",
                 original_source_file_sha256=raw_hash,
                 source_text_sha256=prior_docs[0]["metadata"]["source_text_sha256"],
                 corrected_unit_sha256=digest(text), previous_candidate_ids=predecessors,
                 pdf_source_path=recipe["pdfs"][KEY]["path"],
                 pdf_sha256=recipe["pdfs"][KEY]["sha256"], pdf_pages=chunk_pages,
                 pdf_evidence_ids=evidence_ids, technical_status=TECH_VALID,
                 pdf_page_scope="exact_corrected_span" if unit.article == "57" else "legal_parent",
                 technical_decision=TECH_VALID, exclusion_reasons=["legal_approval_pending"],
                 legal_review_status="pending_review", requires_review=True, excluded=True,
                 exclude_from_retrieval=True, ready_for_embedding=False)
        if unit.article == "5":
            m["issues"].append("renewal_conflict_requires_legal_review")
            m["exclusion_reasons"].append("renewal_conflict_requires_legal_review")
        m["source_trace"] = [f"data/raw/{KEY}.txt", recipe["pdfs"][KEY]["path"],
                             "artifact:corrected_units.json#" + pointer]
        entry = deepcopy(prior_entries[0])
        entry.update(chunk_id=doc.id, content_sha256=m["content_sha256"], parent_id=m["parent_id"],
                     technical_status=TECH_VALID, legal_status="pending_review", excluded=True,
                     ready_for_embedding=False, exclusion_reasons=m["exclusion_reasons"],
                     previous_candidate_ids=predecessors, legal_review_evidence=[],
                     technical_changes=["pdf_demonstrated_extraction_correction", "selective_langchain_regeneration"],
                     parent_required_for_legal_answer=m["parent_required_for_legal_answer"])
        entry["origin"] = {"source_key": KEY, "path": "artifact:corrected_units.json",
                           "json_pointer": pointer, "file_sha256": None,
                           "unit_text_sha256": digest(text), "article": unit.article,
                           "provision": unit.provision, "section": unit.section,
                           "corrected_start": start, "corrected_end": end,
                           "original_cleaned_start": unit.start, "original_cleaned_end": unit.end,
                           "pdf_path": m["pdf_source_path"], "pdf_sha256": m["pdf_sha256"],
                           "pdf_pages": chunk_pages}
        entry["technical_review_evidence"] = deepcopy(prior_entries[0]["technical_review_evidence"])
        entry["pdf_evidence_ids"] = evidence_ids
        entries.append(entry)
        serialized.append({"id": doc.id, "page_content": doc.page_content, "metadata": m})
    if not all(mask[i] for i, char in enumerate(text) if not char.isspace()):
        raise ValueError("LangChain omitted non-whitespace characters of corrected unit")
    return record, serialized, entries


def revised_findings(old, evidence, replacements):
    findings = deepcopy(old)
    resolved = {
        "F-truncation": ["article_57_page14", "article_57_page15"],
        "F-ellipsis-12304": ["article_2_join"], "F-ellipsis-12308": ["article_2_join"],
        "F-ellipsis-18634": ["article_5_join"], "F-ellipsis-18639": ["article_5_join"],
        "F-ellipsis-35111": ["article_43_join"], "F-ellipsis-35116": ["article_43_join"],
        "F-ellipsis-40473": ["article_57_page14", "article_57_page15"],
    }
    for f in findings:
        f["previous_status"] = f["status"]
        fid = f["finding_id"]
        ids = resolved.get(fid)
        if ids:
            f["status"] = "technically_resolved_pdf_extraction"
            f["technical_text_reconstruction_performed"] = True
        elif fid == "F-ellipsis-2557":
            f["status"] = "technically_resolved_literal_pdf_ellipsis_preserved"
            ids = ["preamble_quote"]
        elif fid == "F-missing_numeral_23_5":
            f["status"] = "unresolved_numbering_absence_confirmed_in_pdf"
            ids = ["article_23_missing"]
        elif fid == "F-annex-1":
            f["status"] = "unresolved_108_technical_annex_not_in_supplied_pdf"
            ids = ["annex_108", "annex_227"]
        elif fid == "F-renewal_conflict":
            f["status"] = "unresolved_legal_renewal_interpretation"
            f["legal_resolution"] = None
            ids = ["renewal_39", "renewal_5"]
        if ids:
            f["pdf_evidence_ids"] = ids
            f["pdf_evidence"] = [evidence[eid] for eid in ids]
        previous = f["chunk_ids"]
        f["previous_chunk_ids"] = previous
        f["chunk_ids"] = list(dict.fromkeys(cid for old_id in previous
                                            for cid in replacements.get(old_id, [old_id])))
    findings.append({"finding_id": "F-additional-pdf-material", "status": "unresolved_additional_corpus_coverage",
                     "kind": "out_of_selective_revision_scope", "source_key": KEY,
                     "chunk_ids": [], "technical_text_reconstruction_performed": False,
                     "pdf_evidence_ids": ["additional_uncovered_material"],
                     "pdf_evidence": [evidence["additional_uncovered_material"]]})
    return findings


def build_pdf_bundle(root):
    root = Path(root)
    before = protected_audit(root)
    baseline = root / BASELINE
    baseline_hashes = {p.name: file_hash(p) for p in baseline.iterdir() if p.is_file()}
    original, _ = verify_bundle(root, baseline)
    recipe_hash = file_hash(root / RECIPE)
    recipe = json.loads((root / RECIPE).read_text(encoding="utf-8"))
    if recipe["policy"] != POLICY or recipe["baseline_manifest_id"] != original["manifest_id"]:
        raise ValueError("Unsupported recipe or baseline")
    inventory = pdf_inventory(root, recipe)
    evidence = evidence_records(recipe, inventory)
    prior = [json.loads(s) for s in (baseline / "candidates.jsonl").read_text(encoding="utf-8").splitlines()]
    if len(prior) != 175:
        raise ValueError("Expected 175 baseline candidates")
    unit_text = (root / f"data/cleaned/{KEY}.cleaned.txt").read_text(encoding="utf-8")
    units = [u for u in repaired_units(KEY, unit_text) if u.article in AFFECTED]
    if {u.article for u in units} != AFFECTED or len(units) != 4:
        raise ValueError("Expected four distinct affected legal parents")
    corrected, new_docs, new_entries, mapping, by_article = {}, [], [], {}, {}
    for unit in units:
        old_entries = [e for e in original["entries"] if e["origin"]["source_key"] == KEY
                       and e["origin"]["article"] == unit.article]
        old_docs = [d for d in prior if d["id"] in {e["chunk_id"] for e in old_entries}]
        if not old_docs or len({d["metadata"]["parent_id"] for d in old_docs}) != 1:
            raise ValueError("Ambiguous predecessor parent")
        record, docs, entries = regenerate_unit(unit, recipe, old_docs, old_entries,
                                               old_entries[0]["document_id"],
                                               original["source_hashes"][f"data/raw/{KEY}.txt"])
        corrected[unit.article] = record
        by_article[unit.article] = (docs, entries)
        for doc in old_docs:
            mapping[doc["id"]] = [d["id"] for d in docs]
    inserted = set()
    old_entries_by_id = {e["chunk_id"]: e for e in original["entries"]}
    for doc in prior:
        if doc["id"] not in mapping:
            new_docs.append(deepcopy(doc))
            new_entries.append(deepcopy(old_entries_by_id[doc["id"]]))
        elif doc["metadata"]["article_label"] not in inserted:
            article = doc["metadata"]["article_label"]
            docs, entries = by_article[article]
            new_docs.extend(docs)
            new_entries.extend(entries)
            inserted.add(article)
    corrected_json = canonical(corrected) + "\n"
    for doc in new_docs:
        if doc["id"] not in old_entries_by_id:
            doc["metadata"]["source_file_sha256"] = digest(corrected_json)
    for e in new_entries:
        if e["chunk_id"] not in old_entries_by_id:
            e["origin"]["file_sha256"] = digest(corrected_json)
    candidate_json = "".join(canonical(d) + "\n" for d in new_docs)
    manifest = deepcopy(original)
    manifest.pop("manifest_id")
    manifest.update(schema_version="1.1", policy=POLICY,
                    baseline_manifest_id=original["manifest_id"], baseline_path=BASELINE,
                    baseline_artifact_hashes=baseline_hashes,
                    correction_recipe={"path": RECIPE, "sha256": recipe_hash},
                    pdf_sources=inventory, pdf_evidence=evidence,
                    entries=new_entries, replacements=mapping,
                    findings=revised_findings(original["findings"], evidence, mapping),
                    candidates_sha256=digest(candidate_json), corrected_units_sha256=digest(corrected_json),
                    pdf_inventory_sha256=digest(canonical(inventory) + "\n"),
                    corpus_complete=False, ingestion_enabled=False,
                    automatic_legal_approvals=0, ready_for_embedding=0)
    manifest["manifest_id"] = digest(canonical(manifest))
    summary = {"manifest_id": manifest["manifest_id"], "baseline_manifest_id": original["manifest_id"],
               "previous_candidates": 175, "unchanged_candidates": 175 - len(mapping),
               "replaced_previous_candidates": len(mapping),
               "regenerated_candidates": sum(len(docs) for docs, _ in by_article.values()),
               "corrected_legal_parents": 4, "candidates": len(new_docs),
               "technical_statuses": dict(Counter(e["technical_status"] for e in new_entries)),
               "prior_pending_findings": 12, "pdf_corrected_findings": 8,
               "literal_pdf_ellipsis_preserved": 1, "prior_findings_still_pending": 3,
               "additional_coverage_findings": 1, "legal_reviews_pending": len(new_entries),
               "ready_for_embedding": 0, "automatic_legal_approvals": 0, "remote_calls": 0,
               "protected_files_verified": before["verified_files"], "rag_engine": "legacy"}
    template = [{"manifest_id": manifest["manifest_id"], "chunk_id": e["chunk_id"],
                 "document_id": e["document_id"], "content_sha256": e["content_sha256"],
                 "decision": "pending", "reviewer": None, "reviewed_at": None,
                 "rationale": None, "evidence": []} for e in new_entries]
    files = {"candidates.jsonl": candidate_json, "review_manifest.json": canonical(manifest) + "\n",
             "review_template.jsonl": "".join(canonical(r) + "\n" for r in template),
             "summary.json": json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
             "corrected_units.json": corrected_json, "pdf_inventory.json": canonical(inventory) + "\n"}
    files["checksums.json"] = canonical({n: digest(t) for n, t in files.items()}) + "\n"
    if before != protected_audit(root) or recipe_hash != file_hash(root / RECIPE):
        raise ValueError("Inputs changed during PDF review")
    if baseline_hashes != {p.name: file_hash(p) for p in baseline.iterdir() if p.is_file()}:
        raise ValueError("Baseline artifacts changed during review")
    for item in inventory.values():
        if file_hash(root / item["path"]) != item["sha256"]:
            raise ValueError("PDF changed during revision")
    return manifest, summary, files


def export_pdf_bundle(root, manifest, files):
    root = Path(root).resolve()
    identity = manifest["manifest_id"]
    if set(files) != FILE_NAMES or not re.fullmatch(r"[0-9a-f]{64}", identity):
        raise ValueError("Invalid PDF review file list or identity")
    if (manifest.get("policy") != POLICY
            or identity != digest(canonical({k: v for k, v in manifest.items() if k != "manifest_id"}))
            or files["review_manifest.json"] != canonical(manifest) + "\n"
            or json.loads(files["checksums.json"]) != {n: digest(t) for n, t in files.items() if n != "checksums.json"}):
        raise ValueError("PDF review content and identity disagree")
    destination = root / OUTPUT / ("v1-" + identity[:16])
    if destination.resolve() != destination or any((destination / n).is_symlink() for n in files):
        raise ValueError("Unsafe PDF review destination")
    # Check every target before writing any file; preserve existing versions.
    for name, content in files.items():
        target = destination / name
        if target.exists() and target.read_bytes() != content.encode("utf-8"):
            raise ValueError("Existing PDF review differs; never overwrite it")
    destination.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        target = destination / name
        if not target.exists():
            with target.open("xb") as handle:
                handle.write(content.encode("utf-8"))
    return destination


def verify_pdf_bundle(root, destination):
    destination = Path(destination)
    if destination.is_symlink() or any((destination / n).is_symlink() for n in FILE_NAMES):
        raise ValueError("Symlinked review artifacts are unsupported")
    manifest, summary, files = build_pdf_bundle(root)
    if {p.name for p in destination.iterdir()} != FILE_NAMES:
        raise ValueError("Unexpected PDF review artifacts")
    for name, content in files.items():
        if (destination / name).read_bytes() != content.encode("utf-8"):
            raise ValueError("PDF review differs from reproducible inputs")
    return manifest, summary
