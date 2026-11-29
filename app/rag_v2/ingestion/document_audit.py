"""Reproducible local audit. No OpenAI, PostgreSQL, index builds or source writes."""
from collections import Counter, defaultdict
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from app.documents.cleaner import clean_legal_document
from app.documents.consolidator import _extract_base_articles, _extract_amendment_articles, _apply_modifications
from app.rag_v2.ingestion.adapter import prepare_sources
from app.rag_v2.ingestion.candidates import COMMERCE_KEYS, digest, prepare_candidates, token_count
from app.utils.chunking import ARTICLE_HEADER_PATTERN
from app.utils.docx_extractor import extract_docx_text


def distribution(values):
    values = sorted(values)
    return {"count": len(values), "total": sum(values), "min": min(values, default=0),
            "median": median(values) if values else 0,
            "p95": values[int((len(values)-1)*0.95)] if values else 0,
            "max": max(values, default=0), "under_40": sum(v < 40 for v in values),
            "over_384": sum(v > 384 for v in values),
            "histogram": {f"{a}-{b}": sum(a <= v <= b for v in values)
                          for a, b in [(0,39),(40,127),(128,255),(256,383),(384,511),(512,8191)]}}


def shingles(text):
    words = re.findall(r"\w+", text.casefold())
    return {tuple(words[i:i+5]) for i in range(max(0,len(words)-4))}


def lexical_coverage(source, texts):
    expected = shingles(source)
    found = set().union(*(shingles(t) for t in texts)) if texts else set()
    return {"source_unique_5grams": len(expected), "covered_unique_5grams": len(expected & found),
            "ratio": round(len(expected & found)/len(expected),6) if expected else 1.0,
            "method": "unique_word_5grams; not positional, legal completeness or semantic recall"}


def legacy_assessment(chunks):
    counts = Counter((c["document_id"],c["article_label"]) for c in chunks if c["article_label"])
    texts = Counter(" ".join(c["text"].split()) for c in chunks)
    records = []
    for c in chunks:
        n = token_count(c["text"])
        issues = []
        if n < 40: issues.append("small_fragment")
        if n > 384: issues.append("over_comparison_limit")
        if c["document_id"].startswith("base_"): issues.append("derived_explanation")
        if not c["article_label"]: issues.append("no_article_reference")
        elif counts[(c["document_id"],c["article_label"])] > 1: issues.append("article_split_across_chunks")
        if c["article_label"] and not any(ARTICLE_HEADER_PATTERN.match(line.strip()) for line in c["text"].splitlines()):
            issues.append("continuation_without_article_header")
        if c.get("vigencia") in {"historico","derogado","modificado","no_verificable","vigencia_no_verificable"}:
            issues.append("historical_or_unverified")
        if c.get("requires_review") or c.get("exclude_from_retrieval"): issues.append("explicit_legal_hold")
        if re.search(r"\.{3}|\u2026",c["text"]): issues.append("ellipsis_in_source")
        if texts[" ".join(c["text"].split())] > 1: issues.append("duplicate_text")
        records.append({"chunk_id":c["chunk_id"],"source_key":c["document_id"],
                        "article_label":c["article_label"],"tokens":n,"issues":issues,
                        "technical_reuse_candidate":not issues,
                        "legal_approval":False,"preview":c["text"][:160]})
    return records


def original_audit(originals, raw_sources):
    """Only caller-supplied source paths; never searches the user's folders."""
    result = {}
    ns = {"w":"http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    for key, source in originals.items():
        path = Path(source)
        item = {"available":path.exists(),"official_authenticity_verified":False}
        if path.exists() and key in raw_sources:
            with ZipFile(path) as archive:
                tree = ET.fromstring(archive.read("word/document.xml"))
                item.update(tables=len(tree.findall(".//w:tbl",ns)),
                    tracked_deletions=len(tree.findall(".//w:del",ns)),
                    media_files=sum(n.startswith("word/media/") for n in archive.namelist()),
                    extra_text_parts=[n for n in archive.namelist() if n.endswith(".xml")
                                      and n.startswith(("word/header","word/footer","word/footnotes","word/endnotes"))])
            item.update(file_sha256=sha256(path.read_bytes()).hexdigest(),
                        matches_current_import=extract_docx_text(path)==raw_sources[key].lstrip("\ufeff").strip())
        result[key] = item
    return result


def audit(settings, *, originals=None, max_tokens=512, overlap_tokens=32):
    raw_sources = {key:(settings.raw_data_dir/f"{key}.txt").read_text(encoding="utf-8")
                   for key in COMMERCE_KEYS if (settings.raw_data_dir/f"{key}.txt").exists()}
    if set(raw_sources) != set(COMMERCE_KEYS):
        raise ValueError("The three audited comercio ambulatorio source files are required")
    documents, units, cleaned = prepare_candidates(raw_sources,max_tokens=max_tokens,overlap_tokens=overlap_tokens)
    old = json.loads(settings.processed_chunks_file.read_text(encoding="utf-8"))
    if not isinstance(old,list): raise ValueError("Expected the legacy chunk list")
    assessments = legacy_assessment(old)
    source_reports = []
    for key in raw_sources:
        raw_path = settings.raw_data_dir/f"{key}.txt"
        file_hash = sha256(raw_path.read_bytes()).hexdigest()
        disk_cleaned = settings.cleaned_data_dir/f"{key}.cleaned.txt"
        candidates = [d for d in documents if d.metadata["source_key"]==key]
        covered = bytearray(len(cleaned[key]))
        for d in candidates:
            m=d.metadata
            m["source_file_sha256"]=file_hash
            for start,end in [[m["source_start"],m["source_end"]],*m.get("additional_source_spans",[])]:
                covered[start:end]=b"\x01"*(end-start)
        total=sum(not c.isspace() for c in cleaned[key])
        seen=sum(bool(covered[i]) and not c.isspace() for i,c in enumerate(cleaned[key]))
        source_reports.append({"source_key":key,"raw_file_sha256":file_hash,
            "raw_characters":len(raw_sources[key]),"cleaned_characters":len(cleaned[key]),
            "cleaned_matches_current_cleaner":disk_cleaned.exists() and disk_cleaned.read_text(encoding="utf-8")==cleaned[key],
            "raw_tokens":token_count(raw_sources[key]),"unit_count":sum(u["source_key"]==key for u in units),
            "legacy_chunks":sum(c["document_id"]==key for c in old),"candidate_chunks":len(candidates),
            "legacy_lexical_coverage":lexical_coverage(cleaned[key],[c["text"] for c in old if c["document_id"]==key]),
            "candidate_lexical_coverage":lexical_coverage(cleaned[key],[d.page_content[d.metadata["body_offset"]:] for d in candidates]),
            "candidate_positional_nonwhitespace_coverage":round(seen/total,6) if total else 1.0,
            "missing_nonwhitespace_characters":total-seen,
            "replacement_characters":raw_sources[key].count("\ufffd"),
            "source_ellipses":len(re.findall(r"\.{3}|\u2026",cleaned[key]))})
    replay = prepare_sources(settings)  # Observed stage 4 behavior only; NOT candidate input.
    current = {d.metadata["chunk_id"]:d.page_content for s in replay for d in s.chunks}
    baseline = {c["chunk_id"]:c["text"] for c in old}
    consolidated=json.loads(settings.consolidated_norm_file.read_text(encoding="utf-8"))
    expected,unverified=_apply_modifications(_extract_base_articles(cleaned["ordenanza_108_2012"]),
                                           _extract_amendment_articles(cleaned["ordenanza_227_2019"]))
    consolidated_report={"articles":len(consolidated.get("articles",[])),
        "unverified_articles":len(consolidated.get("unverified_articles",[])),
        "matches_current_consolidator":expected==consolidated.get("articles") and unverified==consolidated.get("unverified_articles"),
        "validation":consolidated.get("validation",{}),
        "caveat":"Same-code reproduction is not independent legal validation"}
    supplemental=[]
    for folder in [settings.faq_data_dir,settings.tramites_data_dir]:
        for path in sorted(folder.glob("*.json")):
            payload=json.loads(path.read_text(encoding="utf-8"))
            supplemental.append({"path":f"data/{folder.name}/{path.name}","sha256":sha256(path.read_bytes()).hexdigest(),
                                 "classification":"derived_faq" if folder==settings.faq_data_dir else "structured_guidance_or_control",
                                 "top_level_records":len(payload),"included_in_candidates":False,
                                 "reason":"Needs item-level source verification; legacy loader is not reused"})
    grid=[]
    for limit in [256,384,512]:
        ds,us,_=prepare_candidates(raw_sources,max_tokens=limit,overlap_tokens=32)
        grid.append({"max_tokens":limit,"overlap_tokens":32,"chunks":len(ds),
                     "total_tokens":sum(d.metadata["token_count"] for d in ds),
                     "split_units":sum(u["parts"]>1 for u in us),
                     "fully_contained_units":sum(u["parts"]==1 for u in us),
                     "max_observed_tokens":max(d.metadata["token_count"] for d in ds),
                     "max_utf8_bytes":max(len(d.page_content.encode('utf-8')) for d in ds),
                     "three_largest_chunks_utf8_bytes":sum(sorted(len(d.page_content.encode('utf-8')) for d in ds)[-3:])})
    decisions=Counter(d.metadata["technical_decision"] for d in documents)
    all_tokens=sum(d.metadata["token_count"] for d in documents)
    review=[d for d in documents if d.metadata["technical_decision"]=="review_before_reuse"]
    review_tokens=sum(d.metadata["token_count"] for d in review)
    queries=[]
    for name,terms in [("renovacion",["renovacion","autorizacion"]),("requisitos",["requisitos","solicitud"]),
                       ("sisa",["sisa","pago"]),("zonas",["zonas","prohibido"])]:
        ranking=[]
        for label,rows in [("legacy",[(c["chunk_id"],c["text"]) for c in old]),
                           ("candidates",[(d.id,d.page_content) for d in documents])]:
            hits=sorted(((sum(t in normalize_text(text) for t in terms),cid) for cid,text in rows),reverse=True)
            ranking.append({"set":label,"top_3":[{"id":cid,"term_matches":score} for score,cid in hits[:3]]})
        queries.append({"query":name,"terms":terms,"diagnostic_only":True,"comparison":ranking})
    issue_counts=Counter(i for a in assessments for i in a["issues"])
    reusable=[a for a in assessments if a["technical_reuse_candidate"]]
    report={"policy":"etapa7-v1","model":"text-embedding-3-small","tokenizer":"cl100k_base",
        "selected_max_tokens":max_tokens,"selected_overlap_tokens":overlap_tokens,
        "sources":source_reports,"original_docx":original_audit(originals or {},raw_sources),
        "consolidated":consolidated_report,"supplemental":supplemental,
        "current_v2_replays_same_legacy_texts_and_ids":current==baseline,
        "legacy":{"statistics":distribution([a["tokens"] for a in assessments]),
                  "by_source":dict(Counter(c["document_id"] for c in old)),"issue_counts":dict(issue_counts),
                  "technical_reuse_candidates":len(reusable),"rejected_for_direct_reuse":len(old)-len(reusable),
                  "exact_duplicate_excess":sum(n-1 for n in Counter(' '.join(c['text'].split()) for c in old).values() if n>1),
                  "all_assessments":assessments},
        "candidates":{"statistics":distribution([d.metadata["token_count"] for d in documents]),
                      "decisions":dict(decisions),"unit_count":len(units),"split_units":sum(u["parts"]>1 for u in units),
                      "ready_for_embedding":0,"approved_for_ordinary_retrieval":0,
                      "exact_duplicate_excess":sum(n-1 for n in Counter(d.page_content for d in documents).values() if n>1),
                      "unit_body_statistics":distribution([u['body_tokens'] for u in units])},
        "sizing_comparison":grid,"deterministic_diagnostics":queries,
        "cost":{"reference_usd_per_million_tokens":0.02,"price_checked":"2026-11-02",
                "source":"https://developers.openai.com/api/docs/models/text-embedding-3-small",
                "all_candidates_tokens":all_tokens,"all_candidates_usd":round(all_tokens*0.02/1_000_000,8),
                "review_pool_tokens":review_tokens,"review_pool_usd":round(review_tokens*0.02/1_000_000,8),
                "authorized_tokens":0,"authorized_cost_usd":0,"actual_cost_usd":0},
        "blockers":["official_provenance_and_complete_sources_require_confirmation",
                    "article_57_truncated_and_later_scope_unavailable", "article_23_5_missing_from_available_numbered_text",
                    "article_39_renewal_conflict", "source_ellipses_need_review", "all_legal_approvals_pending",
                    "semantic_quality_not_measured", "candidate_ingestion_not_connected"]}
    return report,documents,units


def normalize_text(text):
    from app.utils.text_cleaner import normalize_for_search
    return normalize_for_search(text)


def export_candidates(root,report,documents,units):
    """Fixed separate destination; never overwrites different local artifacts."""
    destination=Path(root)/"data/rag_v2_candidates/etapa7"
    expected=Path(root).resolve()/"data/rag_v2_candidates/etapa7"
    if destination.resolve()!=expected or any(p.is_symlink() for p in [destination,*destination.parents]):
        raise ValueError("Candidate destination must not redirect to source or legacy data")
    files={"audit_report.json":json.dumps(report,ensure_ascii=False,indent=2)+"\n",
           "units.json":json.dumps(units,ensure_ascii=False,indent=2)+"\n",
           "candidates.jsonl":"".join(json.dumps({"id":d.id,"page_content":d.page_content,"metadata":d.metadata},ensure_ascii=False)+"\n" for d in documents)}
    for name,content in files.items():
        target=destination/name
        if target.is_symlink() or (target.exists() and target.read_text(encoding="utf-8")!=content):
            raise ValueError("Different candidate output already exists; preserve and review it")
    destination.mkdir(parents=True,exist_ok=True)
    for name,content in files.items():
        target=destination/name
        if not target.exists():
            with target.open("x",encoding="utf-8",newline="\n") as handle: handle.write(content)
    return destination
