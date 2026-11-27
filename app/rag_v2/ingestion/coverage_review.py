"""Stage 7.4: add only missing PDF legal units; preserve all 177 old records."""
from collections import Counter, defaultdict
from copy import deepcopy
import csv
import io
import json
from pathlib import Path

from app.rag_v2.ingestion.candidates import LegalUnit, prepare_candidates
from app.rag_v2.ingestion.pdf_review import KEY, pdf_inventory
from app.rag_v2.ingestion.review_manifest import TECH_VALID, canonical, digest, file_hash, protected_audit

POLICY = "etapa7.4-coverage-v1"
BASELINE = Path("data/rag_v2_candidates/etapa7_3/v1-7518821dc84d9d09")
EXPECTED = "7518821dc84d9d09a79e15dea7b093fa9557eb21a45a17a46174f155a8234346"
RECIPE = Path("docs/rag_v2/etapa7_4_additions.json")
OUTPUT = Path("data/rag_v2_candidates/etapa7_4")


def load_baseline(root):
    """Verify the pinned immutable snapshot without re-segmenting old sources."""
    root = Path(root)
    protected_audit(root)
    path = root / BASELINE
    checksums = json.loads((path / "checksums.json").read_text(encoding="utf-8"))
    expected_names = {"review_manifest.json", "candidates.jsonl", "summary.json", "review_template.jsonl",
                      "corrected_units.json", "pdf_inventory.json"}
    if set(checksums) != expected_names:
        raise ValueError("Unexpected baseline files")
    for name, value in checksums.items():
        if (path / name).is_symlink() or file_hash(path / name) != value:
            raise ValueError("Baseline checksum mismatch")
    m = json.loads((path / "review_manifest.json").read_text(encoding="utf-8"))
    if m["manifest_id"] != EXPECTED or digest(canonical({k: v for k, v in m.items() if k != "manifest_id"})) != EXPECTED:
        raise ValueError("Unsupported baseline identity")
    for name, value in m["source_hashes"].items():
        if file_hash(root / name) != value:
            raise ValueError("Original source changed")
    if file_hash(root / m["correction_recipe"]["path"]) != m["correction_recipe"]["sha256"]:
        raise ValueError("Baseline correction evidence changed")
    for name, value in m["baseline_artifact_hashes"].items():
        if file_hash(root / m["baseline_path"] / name) != value:
            raise ValueError("Stage 7.1 snapshot changed")
    for pdf in m["pdf_sources"].values():
        if file_hash(root / pdf["path"]) != pdf["sha256"]:
            raise ValueError("PDF differs from reviewed source")
    docs = [json.loads(s) for s in (path / "candidates.jsonl").read_text(encoding="utf-8").splitlines()]
    if len(docs) != 177 or len({d["id"] for d in docs}) != 177:
        raise ValueError("Expected 177 unique previous candidates")
    return m, docs


def add_unit(item, pdf, document_id):
    pieces, spans, cursor = [], [], 0
    for segment in item["segments"]:
        if type(segment["page"]) is not int or not 1 <= segment["page"] <= pdf["pages"]:
            raise ValueError("Invalid PDF page")
        text = segment["text"]
        spans.append({"page": segment["page"], "start": cursor, "end": cursor + len(text),
                      "excerpt_sha256": digest(text)})
        pieces.append(text)
        cursor += len(text) + 1
    text = "\n".join(pieces)
    unit = LegalUnit(KEY, 0, len(text), text, item["kind"], item["article"], item["section"], item["provision"])
    docs, _, cleaned = prepare_candidates({KEY: text}, unit_builder=lambda key, value: [unit],
                                         policy=POLICY, chunk_prefix="rag-v2-review74")
    if cleaned[KEY] != text:
        raise ValueError("Transcription changes under normalization; review it explicitly")
    record = {**item, "text": text, "text_sha256": digest(text), "page_spans": spans,
              "pdf_path": pdf["path"], "pdf_sha256": pdf["sha256"],
              "method": "visually_verified_transcription", "legal_approval": False}
    output, entries = [], []
    mask = bytearray(len(text))
    for doc in docs:
        m = doc.metadata
        start, end = m["source_start"], m["source_end"]
        if doc.page_content[m["body_offset"]:] != text[start:end]:
            raise ValueError("LangChain lost source alignment")
        mask[start:end] = b"\x01" * (end - start)
        pages = [s["page"] for s in spans if start < s["end"] and end > s["start"]]
        relation = {"kind": "incorporation" if item["article"] else "complementary_provision",
                    "source_document": KEY, "source_provision": item["provision"],
                    "target_document": "ordenanza_108_2012", "target_article": item["article"] or None,
                    "legal_scope_verified": False}
        m.update(document_id=document_id, source_path="artifact:source_units.json",
                 source_json_pointer=f"/{item['key']}/text", source_file_sha256=None,
                 pdf_source_path=pdf["path"], pdf_sha256=pdf["sha256"], pdf_pages=pages,
                 pdf_page_scope="exact_transcribed_span", addition_key=item["key"],
                 previous_candidate_ids=[], technical_status=TECH_VALID, technical_decision=TECH_VALID,
                 exclusion_reasons=["legal_approval_pending"], modification_relations=[relation],
                 source_trace=[pdf["path"], f"artifact:source_units.json#/{item['key']}/text"],
                 legal_review_status="pending_review", validity_status="pending_review", requires_review=True,
                 excluded=True, exclude_from_retrieval=True, ready_for_embedding=False)
        entry = {"document_id": document_id, "chunk_id": doc.id, "content_sha256": m["content_sha256"],
                 "parent_id": m["parent_id"], "origin": {"source_key": KEY, "article": item["article"] or None,
                    "provision": item["provision"], "section": item["section"],
                    "path": "artifact:source_units.json", "json_pointer": f"/{item['key']}/text",
                    "file_sha256": None, "start": start, "end": end,
                    "pdf_path": pdf["path"], "pdf_sha256": pdf["sha256"], "pdf_pages": pages},
                 "technical_status": TECH_VALID, "legal_status": "pending_review", "excluded": True,
                 "ready_for_embedding": False, "exclusion_reasons": ["legal_approval_pending"],
                 "technical_review_evidence": [{"path": pdf["path"], "file_sha256": pdf["sha256"],
                    "pages": pages, "method": "visual_transcription", "unit_text_sha256": digest(text)}],
                 "legal_review_evidence": [], "modification_relations": [relation],
                 "previous_candidate_ids": [], "technical_changes": ["previously_uncovered_pdf_unit"],
                 "parent_required_for_legal_answer": m["parent_required_for_legal_answer"]}
        output.append({"id": doc.id, "page_content": doc.page_content, "metadata": m})
        entries.append(entry)
    if not all(mask[i] for i, c in enumerate(text) if not c.isspace()):
        raise ValueError("Incomplete transcription coverage")
    return record, output, entries


def coverage_matrix(original, docs, additions, recipe, pdfs):
    groups = defaultdict(list)
    for doc in docs:
        m = doc["metadata"]
        groups[(m["source_key"], m["parent_id"])].append(doc)
    rows = []
    old_ids = {e["chunk_id"] for e in original["entries"]}
    for (key, parent), parts in groups.items():
        m = parts[0]["metadata"]
        article, provision = m["article_label"], m["source_provision"]
        pdf = pdfs.get(key)
        pages, observations = [], []
        if key.startswith("base_"):
            observations.append("Explicación derivada; no es prueba independiente ni se evalúa como norma.")
        elif m.get("addition_key"):
            record = additions[m["addition_key"]]
            pages = sorted({s["page"] for s in record["segments"]})
            observations.extend(record.get("observations", []))
        elif article:
            page_map = recipe["page_map_108"] if key == "ordenanza_108_2012" else recipe["page_map_227"]
            pages = page_map.get(article, [])
        elif key == "ordenanza_108_2012" and provision:
            pages = [14] if provision in {"Primera", "Segunda", "Tercera", "Cuarta"} else [15]
        elif m["unit_kind"] == "preamble":
            pages = [1, 2] if key == "ordenanza_108_2012" else [1, 2, 3, 4]
            observations.append("Contexto/preámbulo; no se promueve a disposición operativa.")
        elif m["unit_kind"] == "closing_formula":
            pages = [15]
        else:
            title = m["section_title"].split(" | ")[0].replace("Í", "I")
            pages = {"TITULO I": [3], "TITULO II": [4], "TITULO III": [5], "TITULO IV": [6],
                     "TITULO V": [8], "TITULO VI": [10], "TITULO VII": [11],
                     "TITULO VIII": [12], "TITULO IX": [13], "TITULO X": [14]}.get(title, [])
        if key in pdfs and not pages:
            raise ValueError("Primary source coverage has no reviewed page map")
        added = parts[0]["id"] not in old_ids
        if article == "23" and key == KEY:
            observations.append("23.5 anunciado sin desarrollo; bloqueo conservado.")
        if (article == "39" and key == "ordenanza_108_2012") or (article == "5" and key == KEY):
            observations.append("15 vs 30 días: sin decisión automática de aplicabilidad.")
        rows.append({"source_key": key, "article": article or None, "provision": provision or None,
                     "section": m["section_title"], "unit_kind": m["unit_kind"], "parent_id": parent,
                     "pdf_path": pdf["path"] if pdf else None, "pdf_pages": pages,
                     "pdf_page_scope": "legal_parent", "candidate_ids": [d["id"] for d in parts],
                     "before_candidate_ids": [] if added else [d["id"] for d in parts],
                     "extraction_status": "visual_pdf_transcription" if added else "preserved_previous_text",
                     "fragmentation_status": "langchain_added" if added else "preserved_unchanged",
                     "observations": observations,
                     "evidence": {"pdf_sha256": pdf["sha256"] if pdf else None,
                                  "content_hashes": {d["id"]: digest(d["page_content"]) for d in parts},
                                  "body_check": "new_units_exact_spans; previous_units_pinned_snapshot",
                                  "page_mapping": "visual_page_inventory; no_new_full_legal_approval"}})
    # The approving ordinance has five ordinal articles on physical page 2,
    # distinct from articles 1..56 of its attached regulation. They were grouped
    # in the old preamble; expose precise aliases without changing those chunks.
    for ordinal in ["PRIMERO", "SEGUNDO", "TERCERO", "CUARTO", "QUINTO"]:
        marker = "ARTÍCULO " + ordinal
        matches = [d for d in docs if d["metadata"]["source_key"] == "ordenanza_108_2012"
                   and d["metadata"]["unit_kind"] == "preamble" and marker in d["page_content"]]
        if not matches:
            raise ValueError("Approving provision missing from previous corpus")
        rows.append({"source_key": "ordenanza_108_2012", "article": None,
                     "provision": marker + " (ordenanza aprobatoria)", "coverage_role": "subdisposition_reference",
                     "pdf_path": pdfs["ordenanza_108_2012"]["path"], "pdf_pages": [2],
                     "candidate_ids": [d["id"] for d in matches], "before_candidate_ids": [d["id"] for d in matches],
                     "extraction_status": "preserved_previous_text", "fragmentation_status": "preserved_preamble_group",
                     "observations": ["Artículo ordinal de aprobación; no confundir con artículo numérico del reglamento. Se conserva el contexto y la exclusión anteriores."],
                     "evidence": {"pdf_sha256": pdfs["ordenanza_108_2012"]["sha256"], "literal_heading": marker,
                                  "content_hashes": {d["id"]: digest(d["page_content"]) for d in matches}}})
    for key, pages, note in [
        ("ordenanza_108_2012", [], "Anexo 1 técnico no incluido en el PDF aportado; sigue faltante."),
        (KEY, [20], "Formulario del Anexo 01; documento complementario no convertido en disposición normativa.")]:
        rows.append({"source_key": key, "article": None, "provision": "Anexo 1",
                     "pdf_path": pdfs[key]["path"], "pdf_pages": pages, "candidate_ids": [],
                     "before_candidate_ids": [], "extraction_status": "not_available" if not pages else "form_inspected_excluded",
                     "fragmentation_status": "not_fragmented", "observations": [note],
                     "evidence": {"pdf_sha256": pdfs[key]["sha256"], "pages_inspected": list(range(1, pdfs[key]["pages"] + 1)) if not pages else pages}})
    return rows


def build_coverage_bundle(root):
    root = Path(root)
    from app.config import get_settings
    if get_settings().rag_engine != "legacy":
        raise ValueError("RAG_ENGINE must remain legacy")
    original, old_docs = load_baseline(root)
    baseline_hashes = {p.name: file_hash(p) for p in (root / BASELINE).iterdir() if p.is_file()}
    recipe_hash = file_hash(root / RECIPE)
    recipe = json.loads((root / RECIPE).read_text(encoding="utf-8"))
    if recipe["policy"] != POLICY or recipe["baseline_manifest_id"] != EXPECTED:
        raise ValueError("Unsupported coverage recipe")
    pdfs = pdf_inventory(root, {"pdfs": original["pdf_sources"]})
    document = next(d for d in original["documents"] if d["source_key"] == KEY)
    additions, extra_docs, extra_entries = {}, [], []
    for item in recipe["units"]:
        if item["key"] in additions:
            raise ValueError("Duplicate source unit")
        record, docs, entries = add_unit(item, pdfs[KEY], document["document_id"])
        additions[item["key"]] = record
        extra_docs.extend(docs)
        extra_entries.extend(entries)
    source_json = canonical(additions) + "\n"
    for doc, entry in zip(extra_docs, extra_entries):
        doc["metadata"]["source_file_sha256"] = digest(source_json)
        entry["origin"]["file_sha256"] = digest(source_json)
    docs = deepcopy(old_docs) + extra_docs
    rows = coverage_matrix(original, docs, additions, recipe, pdfs)
    changes = {"baseline_manifest_id": EXPECTED, "preserved_candidates": len(old_docs),
               "modified_candidates": 0, "added_legal_units": len(additions), "added_candidates": len(extra_docs),
               "new_ids": [d["id"] for d in extra_docs], "reason": "PDF coverage gap after article 57",
               "prior_candidate_ids_for_additions": [], "no_prior_counterpart": True}
    manifest = deepcopy(original)
    manifest.pop("manifest_id")
    manifest.update(schema_version="1.2", policy=POLICY, baseline_manifest_id=EXPECTED,
                    baseline_path=BASELINE.as_posix(), baseline_artifact_hashes=baseline_hashes,
                    coverage_recipe={"path": RECIPE.as_posix(), "sha256": recipe_hash}, pdf_sources=pdfs,
                    entries=deepcopy(original["entries"]) + extra_entries,
                    candidates_sha256=digest("".join(canonical(d) + "\n" for d in docs)),
                    source_units_sha256=digest(source_json), coverage_sha256=digest(canonical(rows) + "\n"),
                    available_pdf_tail_covered=True, corpus_complete=False, ingestion_enabled=False,
                    inherited_artifacts={"corrected_units.json": {
                        "bundle_path": BASELINE.as_posix(),
                        "sha256": original["corrected_units_sha256"]}},
                    corpus_completeness_basis="tail_units_58_64_and_complementary_provisions_present; missing_108_annex_and_23_5_not_invented")
    for finding in manifest["findings"]:
        if finding["finding_id"] == "F-additional-pdf-material":
            finding.update(previous_status=finding["status"], status="technically_resolved_pdf_coverage",
                           chunk_ids=changes["new_ids"], source_units=list(additions),
                           technical_text_reconstruction_performed=True)
    for fid, key in [("F-literal-registro-10", "transitoria-segunda"), ("F-duplicate-final-segunda", "final-segunda-difusion")]:
        manifest["findings"].append({"finding_id": fid, "status": "unresolved_source_editorial_or_legal_review",
                                     "source_key": KEY, "source_unit": key,
                                     "observation": additions[key]["observations"],
                                     "pdf_path": pdfs[KEY]["path"], "pdf_sha256": pdfs[KEY]["sha256"],
                                     "pages": [s["page"] for s in additions[key]["segments"]],
                                     "chunk_ids": [d["id"] for d in extra_docs if d["metadata"]["addition_key"] == key]})
    manifest["manifest_id"] = digest(canonical(manifest))
    summary = {**changes, "manifest_id": manifest["manifest_id"], "candidates": len(docs),
               "coverage_rows": len(rows), "tail_legal_units_before": 0, "tail_legal_units_after": len(additions),
               "technical_statuses": dict(Counter(e["technical_status"] for e in manifest["entries"])),
               "legal_reviews_pending": len(docs), "ready_for_embedding": 0, "remote_operations": 0,
               "protected_files_verified": protected_audit(root)["verified_files"]}
    template = [{"manifest_id": manifest["manifest_id"], "document_id": e["document_id"], "chunk_id": e["chunk_id"],
                 "content_sha256": e["content_sha256"], "decision": "pending", "reviewer": None,
                 "reviewed_at": None, "rationale": None, "evidence": []} for e in manifest["entries"]]
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(["source", "article", "provision", "pages", "candidate_ids", "extraction", "fragmentation", "observations", "evidence"])
    for row in rows:
        writer.writerow([row["source_key"], row.get("article"), row.get("provision"), canonical(row["pdf_pages"]),
                         canonical(row["candidate_ids"]), row["extraction_status"], row["fragmentation_status"],
                         canonical(row["observations"]), canonical(row["evidence"])])
    files = {"candidates.jsonl": "".join(canonical(d) + "\n" for d in docs),
             "review_manifest.json": canonical(manifest) + "\n", "source_units.json": source_json,
             "coverage_matrix.json": canonical(rows) + "\n", "coverage_matrix.csv": stream.getvalue(),
             "changes.json": canonical(changes) + "\n", "summary.json": canonical(summary) + "\n",
             "review_template.jsonl": "".join(canonical(r) + "\n" for r in template)}
    files["checksums.json"] = canonical({n: digest(t) for n, t in files.items()}) + "\n"
    if baseline_hashes != {p.name: file_hash(p) for p in (root / BASELINE).iterdir() if p.is_file()} or recipe_hash != file_hash(root / RECIPE):
        raise ValueError("Inputs changed during coverage review")
    load_baseline(root)
    return manifest, summary, files


def export_coverage_bundle(root, manifest, files):
    root = Path(root).resolve()
    if (manifest["manifest_id"] != digest(canonical({k: v for k, v in manifest.items() if k != "manifest_id"}))
            or manifest["policy"] != POLICY or files["review_manifest.json"] != canonical(manifest) + "\n"
            or json.loads(files["checksums.json"]) != {n: digest(t) for n, t in files.items() if n != "checksums.json"}
            or any(Path(n).name != n for n in files)):
        raise ValueError("Invalid coverage output")
    destination = root / OUTPUT / ("v1-" + manifest["manifest_id"][:16])
    if destination.resolve() != destination or any((destination / n).is_symlink() for n in files):
        raise ValueError("Unsafe coverage destination")
    for name, text in files.items():
        if (destination / name).exists() and (destination / name).read_bytes() != text.encode("utf-8"):
            raise ValueError("Never overwrite an existing coverage version")
    destination.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        if not (destination / name).exists():
            with (destination / name).open("xb") as handle:
                handle.write(text.encode("utf-8"))
    return destination


def verify_coverage_bundle(root, destination):
    manifest, summary, files = build_coverage_bundle(root)
    destination = Path(destination)
    if destination.is_symlink() or {p.name for p in destination.iterdir()} != set(files):
        raise ValueError("Unexpected coverage artifacts")
    for name, text in files.items():
        if (destination / name).is_symlink() or (destination / name).read_bytes() != text.encode("utf-8"):
            raise ValueError("Coverage bundle differs from reproducible sources")
    return manifest, summary
