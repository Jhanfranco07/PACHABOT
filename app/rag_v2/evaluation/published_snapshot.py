"""Verify a new, published-only snapshot without impersonating stage 7 audit.

This checks bytes available in the Git checkout. It never rebuilds legal
sources, validates the missing 45-file audit, or grants legal approval.
"""
from hashlib import sha256
import json
from pathlib import Path

from app.rag_v2.ingestion.review_manifest import canonical, digest

BASELINE = Path("docs/rag_v2/linea_base_publicada_v1.json")
BUNDLE = Path("data/rag_v2_candidates/etapa7_4/v1-e85b8874a0d4ccb4")
QUESTIONS = Path("docs/rag_v2/etapa7_4_questions.json")


def _hash(path):
    return sha256(path.read_bytes()).hexdigest()


def _safe_file(root, name):
    path = Path(name)
    if path.is_absolute() or ".." in path.parts or path.as_posix() != name:
        raise ValueError("Unsafe published snapshot path")
    target = root / path
    if target.is_symlink() or not target.is_file() or not target.resolve().is_relative_to(root.resolve()):
        raise ValueError("Missing or redirected published snapshot file")
    return target


def required_paths(manifest):
    """Scope of the new baseline, derived from public manifest references."""
    paths = {QUESTIONS.as_posix(), BASELINE.as_posix()}
    paths.update(manifest["source_hashes"])
    paths.update("data/rag_v2_candidates/etapa7/" + name for name in manifest["stage7_input_hashes"])
    paths.update(manifest["baseline_path"] + "/" + name for name in manifest["baseline_artifact_hashes"])
    paths.update(item["path"] for item in manifest["pdf_sources"].values())
    paths.update(manifest[key]["path"] for key in ("correction_recipe", "coverage_recipe"))
    paths.update(BUNDLE.as_posix() + "/" + name for name in
                 (*manifest["published_file_names"], "checksums.json"))
    return paths - {BASELINE.as_posix()}


def verify_published_bundle(root, bundle, baseline=BASELINE):
    """Return verified public evidence; historical byte mismatches are reported."""
    root = Path(root).resolve()
    bundle = Path(bundle).resolve()
    if bundle != (root / BUNDLE).resolve() or baseline != BASELINE:
        raise ValueError("Unsupported published bundle or baseline")
    baseline_path = _safe_file(root, BASELINE.as_posix())
    snapshot = json.loads(baseline_path.read_text(encoding="utf-8"))
    if (snapshot.get("schema_version") != 1 or snapshot.get("scope") != "new_published_bytes_only"
            or snapshot.get("historical_audit_reproduced") is not False
            or snapshot.get("bundle") != BUNDLE.as_posix()):
        raise ValueError("Invalid published baseline identity")
    manifest_path = _safe_file(root, (BUNDLE / "review_manifest.json").as_posix())
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    checksums = json.loads(_safe_file(root, (BUNDLE / "checksums.json").as_posix()).read_text(encoding="utf-8"))
    manifest["published_file_names"] = sorted(checksums)
    expected_paths = required_paths(manifest)
    manifest.pop("published_file_names")
    files = snapshot.get("files")
    if not isinstance(files, dict) or set(files) != expected_paths:
        raise ValueError("Published baseline file set differs from manifest references")
    for name, expected in files.items():
        if not isinstance(expected, str) or len(expected) != 64 or _hash(_safe_file(root, name)) != expected:
            raise ValueError("Published baseline checksum mismatch: " + name)
    if set(checksums) != {"candidates.jsonl", "changes.json", "coverage_matrix.csv", "coverage_matrix.json",
                          "review_manifest.json", "review_template.jsonl", "source_units.json", "summary.json"}:
        raise ValueError("Unexpected published bundle files")
    for name, expected in checksums.items():
        if _hash(_safe_file(root, (BUNDLE / name).as_posix())) != expected:
            raise ValueError("Published manifest checksum mismatch")
    identity = manifest["manifest_id"]
    if digest(canonical({k: v for k, v in manifest.items() if k != "manifest_id"})) != identity:
        raise ValueError("Published manifest identity mismatch")
    if manifest["candidates_sha256"] != checksums["candidates.jsonl"]:
        raise ValueError("Published candidates differ from manifest")
    for name, expected in manifest["stage7_input_hashes"].items():
        if files["data/rag_v2_candidates/etapa7/" + name] != expected:
            raise ValueError("Published stage 7 evidence differs from historical reference")
    for name, expected in manifest["baseline_artifact_hashes"].items():
        if files[manifest["baseline_path"] + "/" + name] != expected:
            raise ValueError("Published stage 7.3 evidence differs from historical reference")
    for item in manifest["pdf_sources"].values():
        if files[item["path"]] != item["sha256"]:
            raise ValueError("Published PDF differs from historical reference")
    for key in ("correction_recipe", "coverage_recipe"):
        item = manifest[key]
        if files[item["path"]] != item["sha256"]:
            raise ValueError("Published recipe differs from historical reference")
    mismatches = sorted(name for name, expected in manifest["source_hashes"].items()
                        if files[name] != expected)
    if mismatches != snapshot.get("historical_source_byte_mismatches"):
        raise ValueError("Historical source byte discrepancy changed")
    if _hash(_safe_file(root, QUESTIONS.as_posix())) != snapshot["files"][QUESTIONS.as_posix()]:
        raise ValueError("Published questions changed")
    return manifest, {"verification_mode": "published_bytes_only",
                      "files_verified": len(files), "historical_source_byte_mismatches": mismatches,
                      "historical_audit_reproduced": False,
                      "baseline_sha256": _hash(baseline_path)}
