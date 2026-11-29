"""Stage 7.1: evidence-backed local corrections and an immutable review bundle.

No legal approvals, embeddings, DB connections or source writes. Human decisions
live in a separate ledger and never activate retrieval or ingestion here.
"""
from collections import Counter
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import re
from uuid import uuid5, NAMESPACE_URL

from app.rag_v2.ingestion.candidates import (
    COMMERCE_KEYS, digest, legal_units, prepare_candidates, token_count,
)

POLICY = "etapa7.1-v1"
TECH_VALID = "technically_valid_pending_legal"
BLOCKED = "blocked_document_integrity"
HISTORICAL = "historical_or_superseded"
DERIVED = "derived_explanation_not_primary"
REJECTED = "rejected"
STATES = {TECH_VALID, BLOCKED, HISTORICAL, DERIVED, REJECTED}
FINAL_PATTERN = re.compile(r"(?mi)^(Primera|Segunda|Tercera|Cuarta|Quinta|Sexta|S[eé]tima|Octava)\s*\.\s*-")


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def file_hash(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def protected_audit(root):
    path = Path(root)/".venv/stage7_protected_hashes.json"
    baseline = json.loads(path.read_text(encoding="utf-8"))
    if len(baseline) != 45:
        raise ValueError("Expected the original 45-file protection baseline")
    for name, expected in baseline.items():
        target = (Path(root)/name.replace("\\", "/")).resolve()
        if not target.is_relative_to((Path(root)/"data").resolve()) or file_hash(target) != expected:
            raise ValueError("Protected corpus or legacy file changed")
    return {"verified_files": 45, "baseline_sha256": digest(canonical(baseline))}


def repaired_units(key, text):
    """Only split existing labels and restore literal headings; never edit body text."""
    source_units = legal_units(key, text)
    headings = {}
    if key == "ordenanza_108_2012":
        for unit in source_units:
            if unit.kind == "section_context" and unit.text.lstrip().startswith(("TITULO", "TÍTULO")):
                lines = [line.strip() for line in unit.text.splitlines() if line.strip()]
                if len(lines)>1 and lines[1].isupper() and len(lines[1])<160:
                    headings[unit.section] = unit.section + " | " + lines[1]
    result = []
    for unit in source_units:
        if key == "ordenanza_108_2012" and unit.kind == "section_context" and unit.text.startswith("DISPOSICIONES FINALES"):
            matches = list(FINAL_PATTERN.finditer(unit.text))
            if len(matches) != 8:
                raise ValueError("Final provisions need a fresh structural review")
            closing = re.search(r"(?m)^REGISTRESE,", unit.text)
            end = closing.start() if closing else len(unit.text)
            points = [(0, "section_context", "")] + [(m.start(), "final_provision", m.group(1)) for m in matches]
            if closing: points.append((end, "closing_formula", ""))
            for i,(start,kind,label) in enumerate(points):
                stop = points[i+1][0] if i+1<len(points) else len(unit.text)
                result.append(replace(unit, start=unit.start+start, end=unit.start+stop,
                    text=unit.text[start:stop], kind=kind, article="", provision=label,
                    section="TITULO X | DISPOSICIONES FINALES"))
        else:
            result.append(replace(unit, section=headings.get(unit.section,unit.section)))
    return result


def classify(metadata, body):
    issues = metadata["issues"]
    if metadata["source_key"].startswith("base_"):
        return DERIVED, ["derived_explanation_needs_primary_alignment"]
    if metadata["unit_kind"] in {"preamble", "section_context", "closing_formula"}:
        return REJECTED, ["non_operative_context_or_closing_formula"]
    integrity = [i for i in issues if i in {"ellipsis_in_available_source", "truncated_article_57",
                    "declared_23_5_not_present_as_numbered_text"}]
    if metadata["unit_kind"]=="final_provision" and metadata["source_provision"]=="Octava":
        integrity.append("annex_1_not_available_for_corroboration")
    if integrity:
        return BLOCKED, integrity
    if "historical_or_amended_source_version" in issues:
        return HISTORICAL, ["historical_or_amended_source_version"]
    if len(body.strip())<20:
        return REJECTED, ["insufficient_standalone_text"]
    return TECH_VALID, ["legal_approval_pending"] + [i for i in issues if i=="renewal_conflict_requires_legal_review"]


def _evidence(key, start, end, text, hashes, *, kind="local_source"):
    return {"kind":kind,"path":f"data/cleaned/{key}.cleaned.txt",
            "file_sha256":hashes[f"data/cleaned/{key}.cleaned.txt"],
            "start":start,"end":end,"excerpt_sha256":digest(text[start:end]),
            "excerpt":text[start:end]}


def build_bundle(root):
    root=Path(root)
    protected=protected_audit(root)
    previous=root/"data/rag_v2_candidates/etapa7"
    stage7_hashes={name:file_hash(previous/name) for name in ["candidates.jsonl","units.json","audit_report.json"]}
    old=[json.loads(line) for line in (previous/"candidates.jsonl").read_text(encoding="utf-8").splitlines()]
    old_units=json.loads((previous/"units.json").read_text(encoding="utf-8"))
    old_report=json.loads((previous/"audit_report.json").read_text(encoding="utf-8"))
    if len(old)!=167 or len(old_units)!=138:
        raise ValueError("Stage 7 baseline changed; audit before remapping it")
    hashes={}
    raw={}
    cleaned={}
    for key in COMMERCE_KEYS:
        for folder,suffix in [("raw",".txt"),("cleaned",".cleaned.txt")]:
            rel=f"data/{folder}/{key}{suffix}"
            hashes[rel]=file_hash(root/rel)
        raw[key]=(root/f"data/raw/{key}.txt").read_text(encoding="utf-8")
        cleaned[key]=(root/f"data/cleaned/{key}.cleaned.txt").read_text(encoding="utf-8")
    for name in ["norma_consolidada.json","modification_map.json","corpus_validation_report.json"]:
        hashes[f"data/consolidated/{name}"]=file_hash(root/f"data/consolidated/{name}")
    consolidated=json.loads((root/"data/consolidated/norma_consolidada.json").read_text(encoding="utf-8"))
    for doc in old:
        m=doc["metadata"]
        expected=next(s["raw_file_sha256"] for s in old_report["sources"] if s["source_key"]==m["source_key"])
        if (hashes[f"data/raw/{m['source_key']}.txt"]!=expected or digest(doc["page_content"])!=m["content_sha256"]
                or doc["page_content"][m["body_offset"]:]!=cleaned[m["source_key"]][m["source_start"]:m["source_end"]]):
            raise ValueError("Stage 7 candidate no longer aligns to the available source")
    docs,units,recleaned=prepare_candidates(raw,unit_builder=repaired_units,policy=POLICY,chunk_prefix="rag-v2-review71")
    if cleaned!=recleaned:
        raise ValueError("Cleaned files diverged from the source pipeline")
    documents=[]
    for key in sorted(raw):
        raw_hash=hashes[f"data/raw/{key}.txt"]
        documents.append({"document_id":str(uuid5(NAMESPACE_URL,f"pachabot:comercio:{key}:{raw_hash}")),
            "source_key":key,"path":f"data/raw/{key}.txt","file_sha256":raw_hash,
            "legal_status":"pending_review","official_authenticity_verified":False})
    document_ids={d["source_key"]:d["document_id"] for d in documents}
    entries=[]
    findings=[]
    for doc in docs:
        m=doc.metadata
        key=m["source_key"]
        body=doc.page_content[m["body_offset"]:]
        status,reasons=classify(m,body)
        previous_ids=[d["id"] for d in old if d["metadata"]["source_key"]==key
                      and d["metadata"]["source_start"]<m["source_end"]
                      and d["metadata"]["source_end"]>m["source_start"]]
        m.update(document_id=document_ids[key],source_file_sha256=hashes[f"data/raw/{key}.txt"],
                 technical_status=status,exclusion_reasons=reasons,
                 previous_candidate_ids=previous_ids,technical_decision=status,
                 legal_review_status="pending_review",ready_for_embedding=False)
        evidence=[_evidence(key,m["source_start"],m["source_end"],cleaned[key],hashes)]
        for heading in m["section_title"].split(" | "):
            matches=[x for x in re.finditer(r"(?m)^"+re.escape(heading)+r"[ \t]*$",cleaned[key])
                     if x.start()<=m["unit_start"]]
            if matches:
                match=matches[-1]
                evidence.append(_evidence(key,match.start(),match.end(),cleaned[key],hashes,kind="literal_source_heading"))
        if m["unit_kind"] in {"amending_provision","final_provision"}:
            line_end=cleaned[key].find("\n",m["unit_start"])
            if line_end<0: line_end=m["unit_end"]
            evidence.append(_evidence(key,m["unit_start"],line_end,cleaned[key],hashes,kind="source_provision_heading"))
        relations=[{"kind":"declared_modification_rule","rule":r,"legal_scope_verified":False} for r in m["modification_rules"]]
        if key=="ordenanza_108_2012" and m["section_title"].split(" | ")[0] in {"TITULO I","TÍTULO I"}:
            relations.append({"kind":"title_scope_requires_legal_review","related_source":"ordenanza_227_2019",
                              "provision":"Articulo Primero","target_title":"TITULO I"})
        if key=="ordenanza_108_2012" and m["article_label"]=="39":
            relations.append({"kind":"potential_renewal_conflict","related_source":"ordenanza_227_2019",
                              "target_article":"5","provision":"Articulo Tercero","legal_resolution":None})
        technical_changes=[]
        old_sections={d["metadata"]["section_title"] for d in old if d["id"] in previous_ids}
        if m["section_title"] not in old_sections:
            technical_changes.append("literal_section_heading_restored")
        if m["unit_kind"]=="final_provision":
            technical_changes.append("final_provision_separated_from_section_context")
        technical_changes.append("document_identity_and_review_status_separated")
        entries.append({"document_id":document_ids[key],"chunk_id":doc.id,
            "content_sha256":m["content_sha256"],"parent_id":m["parent_id"],
            "origin":{"source_key":key,"path":m["source_path"],"file_sha256":m["source_file_sha256"],
                      "article":m["article_label"] or None,"provision":m["source_provision"] or None,
                      "section":m["section_title"],"cleaned_start":m["source_start"],"cleaned_end":m["source_end"]},
            "technical_status":status,"legal_status":"pending_review","excluded":True,
            "ready_for_embedding":False,"exclusion_reasons":reasons,
            "technical_review_evidence":evidence,"legal_review_evidence":[],
            "modification_relations":relations,"previous_candidate_ids":previous_ids,
            "technical_changes":technical_changes,
            "parent_required_for_legal_answer":m["parent_required_for_legal_answer"]})
    # Findings identify exact existing spans. No wording is repaired from secondary explanations.
    for key,article,kind in [("ordenanza_227_2019","57","truncation"),
                             ("ordenanza_227_2019","23","missing_numeral_23_5"),
                             ("ordenanza_108_2012","39","renewal_conflict")]:
        matching=[e for e in entries if e["origin"]["source_key"]==key and e["origin"]["article"]==article]
        unit=next(u for u in old_units if u["source_key"]==key and u["article_label"]==article)
        evidence=[_evidence(key,unit["start"],unit["end"],cleaned[key],hashes)]
        if kind=="renewal_conflict":
            other=next(u for u in old_units if u["source_key"]=="ordenanza_227_2019" and u["article_label"]=="5")
            evidence.append(_evidence("ordenanza_227_2019",other["start"],other["end"],cleaned["ordenanza_227_2019"],hashes))
        findings.append({"finding_id":f"F-{kind}","kind":kind,"source_key":key,"article":article,
            "chunk_ids":[e["chunk_id"] for e in matching],"status":"unresolved_external_or_legal_review",
            "technical_text_reconstruction_performed":False,"evidence":evidence})
        collection="unverified_articles" if article=="57" else "articles"
        for index,record in enumerate(consolidated[collection]):
            if record["article_label"]==article:
                findings[-1]["consolidated_reference"]={
                    "path":"data/consolidated/norma_consolidada.json",
                    "file_sha256":hashes["data/consolidated/norma_consolidada.json"],
                    "json_pointer":f"/{collection}/{index}",
                    "record_sha256":digest(canonical(record)),
                    "validation_notes":record.get("validation_notes",[]),
                    "conflict_note":record.get("conflict_note"),
                    "independent_legal_verification":False}
    for match in re.finditer(r"\.{3}|\u2026",cleaned["ordenanza_227_2019"]):
        start,end=match.span()
        matching=[e for e in entries if e["origin"]["source_key"]=="ordenanza_227_2019"
                  and e["origin"]["cleaned_start"]<=start<e["origin"]["cleaned_end"]]
        findings.append({"finding_id":f"F-ellipsis-{start}","kind":"ellipsis","source_key":"ordenanza_227_2019",
                         "article":matching[0]["origin"]["article"] if matching else None,
                         "chunk_ids":[e["chunk_id"] for e in matching],"status":"unresolved_external_corroboration",
                         "technical_text_reconstruction_performed":False,
                         "evidence":[_evidence("ordenanza_227_2019",max(0,start-80),min(len(cleaned['ordenanza_227_2019']),end+100),cleaned['ordenanza_227_2019'],hashes)]})
    annex=[e for e in entries if "annex_1_not_available_for_corroboration" in e["exclusion_reasons"]]
    findings.append({"finding_id":"F-annex-1","kind":"unavailable_cross_referenced_annex",
                     "source_key":"ordenanza_108_2012","article":None,"provision":"Octava",
                     "chunk_ids":[e["chunk_id"] for e in annex],"status":"unresolved_external_corroboration",
                     "technical_text_reconstruction_performed":False,
                     "evidence":[ev for e in annex for ev in e["technical_review_evidence"] if ev["kind"]=="local_source"]})
    for change,fid,kind in [("literal_section_heading_restored","F-headings-restored","literal_source_heading"),
                            ("final_provision_separated_from_section_context","F-final-provisions-split","source_provision_heading")]:
        affected=[e for e in entries if change in e["technical_changes"]]
        unique_evidence={canonical(ev):ev for e in affected for ev in e["technical_review_evidence"] if ev["kind"]==kind}
        findings.append({"finding_id":fid,"kind":change,"source_key":"ordenanza_108_2012","article":None,
                         "chunk_ids":[e["chunk_id"] for e in affected],"status":"technically_resolved",
                         "technical_text_reconstruction_performed":False,"evidence":list(unique_evidence.values())})
    records=[{"id":d.id,"page_content":d.page_content,"metadata":d.metadata} for d in docs]
    candidate_text="".join(canonical(d)+"\n" for d in records)
    manifest={"schema_version":"1.0","policy":POLICY,"scope":"comercio_ambulatorio_only",
              "protected_files":protected,"source_hashes":hashes,"stage7_input_hashes":stage7_hashes,
              "documents":documents,"entries":entries,"findings":findings,
              "candidates_sha256":digest(candidate_text),"automatic_legal_approvals":0,
              "ready_for_embedding":0}
    manifest["manifest_id"]=digest(canonical(manifest))
    summary={"manifest_id":manifest["manifest_id"],"source_documents":len(documents),
             "previous_candidates":len(old),"candidates":len(entries),
             "technical_statuses":dict(Counter(e["technical_status"] for e in entries)),
             "legal_reviews_pending":len(entries),"ready_for_embedding":0,
             "technical_changes":dict(Counter(c for e in entries for c in e["technical_changes"])),
             "unresolved_findings":sum(f['status'].startswith('unresolved') for f in findings),
             "resolved_technical_findings":sum(f['status']=='technically_resolved' for f in findings),
             "total_tokens":sum(token_count(d.page_content) for d in docs),
             "exact_duplicate_content_excess":sum(n-1 for n in Counter(d.page_content for d in docs).values() if n>1),
             "remote_calls":0,"protected_files_verified":45}
    template=[{"manifest_id":manifest["manifest_id"],"chunk_id":e["chunk_id"],
               "document_id":e["document_id"],"content_sha256":e["content_sha256"],
               "decision":"pending","reviewer":None,"reviewed_at":None,"rationale":None,"evidence":[]}
              for e in entries]
    files={"candidates.jsonl":candidate_text,"review_manifest.json":canonical(manifest)+"\n",
           "review_template.jsonl":"".join(canonical(r)+"\n" for r in template),
           "summary.json":json.dumps(summary,ensure_ascii=False,indent=2)+"\n"}
    files["checksums.json"]=canonical({name:digest(content) for name,content in files.items()})+"\n"
    return manifest,summary,files


def export_bundle(root,manifest,files):
    names={"candidates.jsonl","review_manifest.json","review_template.jsonl","summary.json","checksums.json"}
    if set(files)!=names or not re.fullmatch(r"[0-9a-f]{64}",manifest["manifest_id"]):
        raise ValueError("Invalid review output identity or file list")
    destination=Path(root)/"data/rag_v2_candidates/etapa7_1"/("v1-"+manifest["manifest_id"][:16])
    if destination.resolve()!=Path(root).resolve()/"data/rag_v2_candidates/etapa7_1"/destination.name:
        raise ValueError("Unsafe review output destination")
    for name,text in files.items():
        target=destination/name
        if target.is_symlink() or (target.exists() and target.read_text(encoding="utf-8")!=text):
            raise ValueError("Existing review output differs; preserve it as a separate version")
    destination.mkdir(parents=True,exist_ok=True)
    for name,text in files.items():
        target=destination/name
        if not target.exists():
            with target.open("x",encoding="utf-8",newline="\n") as handle: handle.write(text)
    return destination


def verify_bundle(root,destination):
    """Verify hashes AND reproduce policy v1 against unchanged local evidence."""
    destination=Path(destination)
    checksums=json.loads((destination/"checksums.json").read_text(encoding="utf-8"))
    names={"candidates.jsonl","review_manifest.json","review_template.jsonl","summary.json"}
    if set(checksums)!=names:
        raise ValueError("Unexpected review files in checksum registry")
    for name,expected in checksums.items():
        if file_hash(destination/name)!=expected:
            raise ValueError("Review artifact checksum mismatch")
    manifest=json.loads((destination/"review_manifest.json").read_text(encoding="utf-8"))
    identity=manifest["manifest_id"]
    if digest(canonical({k:v for k,v in manifest.items() if k!="manifest_id"}))!=identity:
        raise ValueError("Manifest identity mismatch")
    expected,summary,files=build_bundle(root)
    if expected!=manifest:
        raise ValueError("Manifest differs from the supported policy and current evidence")
    for name,text in files.items():
        if (destination/name).read_text(encoding="utf-8")!=text:
            raise ValueError("Review content differs from the reproducible snapshot")
    return manifest,summary


def verify_ledger(manifest,records):
    """Validate human-entered decisions bound to a version. No state changes.

    This does not authenticate the reviewer or grant authority. It only checks
    completeness, content binding and that technically blocked entries cannot
    be approved in this version. Authorization is a separate human process.
    """
    from datetime import datetime
    entries={e["chunk_id"]:e for e in manifest["entries"]}
    counts=Counter()
    seen=set()
    for record in records:
        cid=record["chunk_id"]
        if cid in seen or cid not in entries:
            raise ValueError("Unknown or duplicate reviewed fragment")
        seen.add(cid)
        entry=entries[cid]
        if (record["manifest_id"]!=manifest["manifest_id"] or record["content_sha256"]!=entry["content_sha256"]
                or record["document_id"]!=entry["document_id"]):
            raise ValueError("Review is bound to a different document, content or manifest")
        decision=record["decision"]
        if decision not in {"pending","approved","rejected"}:
            raise ValueError("Unknown human review decision")
        if decision!="pending":
            if not all(isinstance(record.get(k),str) and record[k].strip() for k in ["reviewer","reviewed_at","rationale"]):
                raise ValueError("Human review identity, timestamp and rationale required")
            stamp=datetime.fromisoformat(record["reviewed_at"])
            if stamp.tzinfo is None:
                raise ValueError("Human review timestamp must specify a timezone")
            if not isinstance(record.get("evidence"),list) or not record["evidence"] or not all(
                    isinstance(e,str) and e.strip() for e in record["evidence"]):
                raise ValueError("Human review evidence references required")
        if decision=="approved" and entry["technical_status"]!=TECH_VALID:
            raise ValueError("Blocked, historical, derived or rejected fragments require a new technical version")
        counts[decision]+=1
    return {"review_records":len(records),"decisions":dict(counts),
            "automatic_activation":False,"ready_for_embedding":0}
