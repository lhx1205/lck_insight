#!/usr/bin/env python3
"""LCK Insight 04-2: build 173 RAG1 champion documents from local Riot JSON.

No API calls, no changes to source files, no ChromaDB writes.
Run from project root: python scripts/04_2_build_champion_texts.py
"""
from __future__ import annotations

import argparse
import hashlib
import html
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from datetime import datetime, timezone

EXPECTED_COUNT = 173
SLOTS = ("Q", "W", "E", "R")


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() in {"br", "p", "div", "li"}:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag.lower() in {"p", "div", "li"}:
            self.parts.append(" ")

    def handle_data(self, data):
        self.parts.append(data)


def clean(value):
    parser = PlainText()
    parser.feed(str(value or ""))
    parser.close()
    return re.sub(r"\s+", " ", html.unescape("".join(parser.parts))).strip()


def feature(description, max_chars=220):
    """Extract one complete source sentence; never synthesize game mechanics."""
    text = clean(description)
    if not text:
        return ""
    match = re.search(r"(?<=[.!?。])\s+", text)
    candidate = text[:match.start()].strip() if match else text
    # Keep a complete sourced sentence, including when it exceeds the guideline.
    return candidate


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def make_document(cid, base, detail, version, warnings):
    require(isinstance(base, dict) and isinstance(detail, dict), f"{cid}: object expected")
    require(base.get("id") == cid and detail.get("id") == cid, f"{cid}: Riot ID mismatch")
    for field in ("name", "title"):
        require(clean(base.get(field)) and base.get(field) == detail.get(field), f"{cid}: {field} missing/mismatch")
    tags = base.get("tags")
    require(isinstance(tags, list) and tags and all(isinstance(x, str) and x.strip() for x in tags), f"{cid}: tags invalid")
    require(str(base.get("key", "")).isdigit(), f"{cid}: champion key invalid")
    require(clean(base.get("blurb")), f"{cid}: blurb missing")
    require(clean(detail.get("lore")), f"{cid}: lore missing")
    passive = detail.get("passive")
    require(isinstance(passive, dict) and clean(passive.get("name")) and clean(passive.get("description")), f"{cid}: passive missing")
    skills = detail.get("skills")
    require(isinstance(skills, dict), f"{cid}: skills missing")
    for slot in SLOTS:
        skill = skills.get(slot)
        require(isinstance(skill, dict) and clean(skill.get("name")) and clean(skill.get("description")), f"{cid}: {slot} missing")

    resource = clean(base.get("partype"))
    if not resource:
        warnings.append({"champion_id": cid, "type": "empty_resource_type", "handling": "원본 값 유지; 검색 텍스트는 '공식 데이터에 자원 유형 미기재'로 표시"})
    src = f"https://ddragon.leagueoflegends.com/cdn/{version}/data/ko_KR/champion/{cid}.json"
    metadata = {
        "item_id": f"champion:{cid}",
        "item_type": "champion",
        "champion_id": cid,
        "champion_key": str(base["key"]),
        "name_ko": base["name"],
        "title": base["title"],
        "tags": ",".join(tags),
        "resource_type": resource,
        "data_version": version,
        "source": "Riot Data Dragon",
        "source_url": src,
    }
    lines = [
        f"챔피언 이름: {clean(base['name'])}",
        f"Riot ID: {cid}",
        f"칭호: {clean(base['title'])}",
        f"역할군: {', '.join(tags)}",
        f"자원 유형: {resource or '공식 데이터에 미기재'}",
        f"배경 요약: {clean(base['blurb'])}",
        f"패시브 - {clean(passive['name'])}: {feature(passive['description'])}",
    ]
    for slot in SLOTS:
        skill = skills[slot]
        lines.append(f"{slot} - {clean(skill['name'])}: {feature(skill['description'])}")
    return {"id": metadata["item_id"], "text": "\n".join(lines), "metadata": metadata}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, help="LCK_Insight directory (default: parent of scripts folder)")
    args = p.parse_args()
    root = (args.root or Path(__file__).resolve().parent.parent).resolve()
    base_file = root / "data/riot/champion.json"
    detail_file = root / "data/riot/champion_details.json"
    for file in (base_file, detail_file):
        require(file.is_file(), f"Missing input: {file}")
    base_bytes, detail_bytes = base_file.read_bytes(), detail_file.read_bytes()
    base, details = json.loads(base_bytes), json.loads(detail_bytes)
    require(isinstance(base.get("data"), dict) and isinstance(details.get("data"), dict), "Invalid Riot JSON data")
    b, d = base["data"], details["data"]
    version = base.get("version")
    require(isinstance(version, str) and version and version == details.get("version"), "Data Dragon version mismatch")
    require(len(b) == EXPECTED_COUNT and len(d) == EXPECTED_COUNT, f"Expected 173 champions, got {len(b)}/{len(d)}")
    require(set(b) == set(d), "Champion ID sets differ")
    keys = [str(x.get("key")) for x in b.values()]
    require(len(set(keys)) == EXPECTED_COUNT, "Duplicate champion key")
    warnings = []
    docs = [make_document(cid, b[cid], d[cid], version, warnings) for cid in sorted(b)]
    ids = [x["id"] for x in docs]
    require(len(set(ids)) == EXPECTED_COUNT, "Duplicate item IDs")
    require(all("<" not in x["text"] and ">" not in x["text"] for x in docs), "Uncleaned HTML marker remains")
    require(all(all(isinstance(v, str) for v in x["metadata"].values()) for x in docs), "Non-scalar metadata")
    output = root / "data/processed/04_2_champion_rag1.jsonl"
    report_path = root / "reports/04_2_champion_text_report.json"
    payload = "".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in docs).encode("utf-8")
    report = {
        "stage": "04-2", "status": "local_checks_passed", "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "inputs": {str(base_file.relative_to(root)): sha(base_bytes), str(detail_file.relative_to(root)): sha(detail_bytes)},
        "output": str(output.relative_to(root)), "output_sha256": sha(payload),
        "counts": {"champions": len(b), "detail_champions": len(d), "generated_records": len(docs), "unique_ids": len(set(ids)), "empty_resource_type": len(warnings)},
        "checks": {"id_sets_equal": True, "version_equal": True, "required_fields_and_skills": True, "one_text_per_champion": True, "metadata_scalar": True, "html_cleaned": True},
        "data_version": version, "warnings": warnings,
        "sample": next(x for x in docs if x["id"] == "champion:Azir"),
        "pending": ["04-3 ChromaDB embedding/index/re-run not performed", "Official Data Dragon URLs not checked over network", "16.21.1 snapshot must not be represented as historical 2024-2025 gameplay"],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(payload)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("[04-2] status: local_checks_passed")
    print(f"[04-2] version: {version}")
    print(f"[04-2] generated: {len(docs)}, unique IDs: {len(set(ids))}")
    print(f"[04-2] warnings: {len(warnings)} (empty resource type)")
    print(f"[04-2] data: {output}")
    print(f"[04-2] report: {report_path}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, json.JSONDecodeError) as error:
        print(f"[04-2] FAILED: {error}", file=sys.stderr)
        sys.exit(1)
