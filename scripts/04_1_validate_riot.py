"""LCK Insight 04-1: read-only Riot source validation (Python 3.10+).

Run from project root: python scripts/04_1_validate_riot.py
Only writes reports/04_1_riot_validation_report.json.
"""
from __future__ import annotations
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse


def record_path(root: Path, rel: str) -> dict:
    p = root / rel
    return {"path": rel, "exists": p.is_file(),
            "bytes": p.stat().st_size if p.is_file() else None,
            "sha256": hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None}


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def nonblank(s):
    return isinstance(s, str) and bool(s.strip())


def is_http_url(s):
    return isinstance(s, str) and urlparse(s).scheme in ("http", "https") and bool(urlparse(s).netloc)


def audit(root: Path) -> dict:
    errors, warnings, pending = [], [], []
    srcs = {k: record_path(root, f"data/riot/{k}") for k in ("champion.json", "champion_details.json")}
    result = {"stage": "04-1", "checked_at_utc": datetime.now(timezone.utc).isoformat(),
              "project_root": str(root), "read_only_sources": True, "files": srcs,
              "checks": {}, "counts": {}, "samples": {}, "errors": errors,
              "warnings": warnings, "pending": pending}
    if not all(x["exists"] for x in srcs.values()):
        errors.append("필수 파일이 없음: data/riot/champion.json 또는 champion_details.json")
        result["status"] = "failed"
        return result
    try:
        basic = load_json(root / "data/riot/champion.json")
        detail = load_json(root / "data/riot/champion_details.json")
    except (OSError, ValueError) as exc:
        errors.append(f"챔피언 JSON 파싱 실패: {type(exc).__name__}")
        result["status"] = "failed"
        return result
    a, b = basic.get("data"), detail.get("data")
    if not isinstance(a, dict) or not isinstance(b, dict):
        errors.append("양쪽 JSON에 객체형 data가 필요함")
        result["status"] = "failed"
        return result
    result["counts"].update({"champions": len(a), "champion_details": len(b)})
    result["checks"]["champion_count_173"] = len(a) == 173
    result["checks"]["detail_count_173"] = len(b) == 173
    result["checks"]["id_sets_match"] = set(a) == set(b)
    result["checks"]["version_match"] = nonblank(basic.get("version")) and basic.get("version") == detail.get("version")
    result["versions"] = {"champion": basic.get("version"), "champion_details": detail.get("version")}
    bad_ids, bad_names, bad_keys, missing_fields, missing_skills, missing_resources, tagged = [], [], [], [], [], [], []
    keys = []
    for champ_id, ch in a.items():
        if not isinstance(ch, dict):
            bad_ids.append(champ_id)
            continue
        if ch.get("id") != champ_id or ch.get("version") != basic.get("version"):
            bad_ids.append(champ_id)
        if not nonblank(ch.get("key")):
            bad_keys.append(champ_id)
        else:
            keys.append(ch["key"])
        for field in ("name", "title", "blurb"):
            if not nonblank(ch.get(field)):
                missing_fields.append(f"{champ_id}.{field}")
        if not isinstance(ch.get("tags"), list) or not ch["tags"]:
            missing_fields.append(f"{champ_id}.tags")
        if not nonblank(ch.get("partype")):
            missing_resources.append(champ_id)
        dc = b.get(champ_id)
        if not isinstance(dc, dict):
            continue
        if dc.get("id") != champ_id or any(ch.get(field) != dc.get(field) for field in ("name", "title")):
            bad_names.append(champ_id)
        if not nonblank(dc.get("lore")):
            missing_fields.append(f"{champ_id}.lore")
        pas = dc.get("passive")
        if not isinstance(pas, dict) or not all(nonblank(pas.get(f)) for f in ("name", "description")):
            missing_fields.append(f"{champ_id}.passive")
        if isinstance(pas, dict) and re.search(r"<[^>]+>", str(pas.get("description", ""))):
            tagged.append(champ_id)
        spells = dc.get("skills")
        for spell in "QWER":
            s = spells.get(spell) if isinstance(spells, dict) else None
            if not isinstance(s, dict) or not all(nonblank(s.get(f)) for f in ("name", "description")):
                missing_skills.append(f"{champ_id}.{spell}")
    result["checks"].update({"base_ids_and_versions": not bad_ids,
        "unique_numeric_keys": len(keys) == len(a) and len(set(keys)) == len(keys),
        "detail_ids_names_titles": not bad_names,
        "mandatory_text_present": not missing_fields,
        "passive_qwer_present": not missing_skills})
    result["counts"].update({"unique_keys": len(set(keys)), "missing_resource_type": len(missing_resources),
        "passive_html_tag_champions": len(tagged), "missing_skill_slots": len(missing_skills)})
    result["samples"].update({"missing_resources": missing_resources[:20],
        "passive_html_tag_ids": tagged[:12], "bad_ids": bad_ids[:12],
        "missing_fields": missing_fields[:20], "missing_skills": missing_skills[:12]})
    if missing_resources:
        warnings.append(f"partype 빈 값 {len(missing_resources)}개: 원본을 임의 보정하지 말고 04-2 파생 텍스트에서 처리")
    if tagged:
        warnings.append(f"패시브 HTML 태그 포함 챔피언 {len(tagged)}개: 04-2에서 의미 보존 정제 필요")
    if not all(result["checks"].values()):
        errors.append("챔피언 구조 또는 173개/ID 정합성 필수 검사 실패. checks 확인")
    patches_dir = root / "data/riot/patch_notes"
    patch_files = sorted(patches_dir.glob("patch_*.json")) if patches_dir.is_dir() else []
    result["counts"]["patch_files"] = len(patch_files)
    result["checks"]["patch_files_37"] = len(patch_files) == 37 if patches_dir.is_dir() else None
    patch_issues, patch_shapes, patch_urls, patch_versions = [], Counter(), [], []
    for p in patch_files:
        try:
            obj = load_json(p)
            if not isinstance(obj, (dict, list)):
                patch_issues.append(f"{p.name}: JSON 루트가 객체/리스트가 아님")
                continue
            patch_shapes[type(obj).__name__] += 1
            if isinstance(obj, dict):
                patch_versions.append(str(obj.get("version") or obj.get("patch") or ""))
                url = obj.get("url") or obj.get("source_url")
                if url is not None:
                    patch_urls.append({"file": p.name, "url_valid_shape": is_http_url(url)})
        except (OSError, ValueError):
            patch_issues.append(f"{p.name}: 파싱 오류")
    result["patch_notes"] = {"file_names": [p.name for p in patch_files],
                             "root_shapes": dict(patch_shapes), "versions": patch_versions,
                             "url_shape_checks": patch_urls, "issues": patch_issues}
    if not patches_dir.is_dir():
        pending.append("패치 노트 디렉터리 미발견: data/riot/patch_notes")
    elif len(patch_files) != 37:
        warnings.append(f"패치 노트 37건 기대, 현재 {len(patch_files)}건")
    if patch_issues:
        errors.append("패치 파일 중 파싱/형식 오류 있음")
    if patch_files:
        pending.append("패치 37건의 실제 본문 필드, 발행일, 공식 URL 접근성, 2024~2026 범위는 04-4에서 상세 검증")
    fearless_path = root / "data/riot/fearless/fearless_rules.json"
    result["files"]["fearless_rules.json"] = record_path(root, "data/riot/fearless/fearless_rules.json")
    if fearless_path.is_file():
        try:
            obj = load_json(fearless_path)
            result["fearless"] = {"root_type": type(obj).__name__,
                                  "top_fields": list(obj)[:25] if isinstance(obj, dict) else [],
                                  "list_count": len(obj) if isinstance(obj, list) else None}
            pending.append("피어리스 JSON의 2건 요약 구조·규칙 시점별 공식 원문 대응은 04-4에서 검증")
        except (OSError, ValueError):
            errors.append("fearless_rules.json 파싱 오류")
    else:
        pending.append("피어리스 JSON 미발견: data/riot/fearless/fearless_rules.json")
    pending.extend(["외부 공식 URL의 현재 접근·진위는 네트워크 확인 미실시",
                    "03-7의 시리즈 593건 공식 ID 대조/누락 세트/원본 CSV 완전성은 이 검증 범위 밖",
                    "ChromaDB 색인, 임베딩 및 F2001~F2012 실행 결과는 이 단계에서 미검증"])
    result["status"] = "failed" if errors else "local_checks_passed_with_pending_evidence"
    return result


def main():
    # Default is parent of this script's scripts/ directory.
    root = Path(sys.argv[1]).expanduser().resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
    report = audit(root)
    out = root / "reports" / "04_1_riot_validation_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[04-1] status: {report['status']}")
    print(f"[04-1] counts: {report.get('counts', {})}")
    print(f"[04-1] failed checks: {[k for k,v in report['checks'].items() if v is False]}")
    print(f"[04-1] warnings: {len(report['warnings'])}, pending: {len(report['pending'])}")
    print(f"[04-1] report: {out}")
    return 1 if report["status"] == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())
