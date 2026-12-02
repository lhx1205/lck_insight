#!/usr/bin/env python3
"""LCK Insight 04-3: incrementally index RAG 1 champion texts in persistent Chroma.

Run from project root:
    python scripts/04_3_index_champion_rag1.py
    python scripts/04_3_index_champion_rag1.py  # prove no new embeddings

Checks 04-2 hashes; never modifies the original Riot JSON or 04-2 JSONL.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
from importlib import metadata as package_metadata
import json
import os
from pathlib import Path
import sys

EXPECTED_COUNT = 173
COLLECTION_NAME = "lck_champion_meta"
EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIMENSION = 1536
GMS_DEFAULT_BASE_URL = "https://gms.ssafy.io/gmsapi/api.openai.com/v1/"
EXPECTED_PACKAGES = {
    "langchain": "1.3.14", "langgraph": "1.2.10", "langsmith": "0.10.17",
    "langchain-core": "1.6.0", "langchain-openai": "1.4.3",
    "langchain-community": "0.4.2", "langchain-chroma": "1.1.0",
    "langchain-text-splitters": "1.1.2", "chromadb": "1.5.9",
    "openai": "2.54.0", "streamlit": "1.62.0", "requests": "2.34.2",
    "python-dotenv": "1.2.3", "typing-extensions": "4.16.0",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checksum(value):
    return hashlib.sha256(value).hexdigest()


def package_versions():
    versions, mismatch = {}, []
    for name, expected in EXPECTED_PACKAGES.items():
        try:
            actual = package_metadata.version(name)
        except package_metadata.PackageNotFoundError:
            actual = None
        versions[name] = {"required": expected, "installed": actual}
        if actual != expected:
            mismatch.append(f"{name}: expected {expected}, installed {actual or 'NOT INSTALLED'}")
    return versions, mismatch


def load_documents(root):
    path = root / "data/processed/04_2_champion_rag1.jsonl"
    prev_path = root / "reports/04_2_champion_text_report.json"
    require(path.is_file(), f"04-2 JSONL missing: {path}")
    require(prev_path.is_file(), f"04-2 report missing: {prev_path}")
    raw = path.read_bytes()
    previous = json.loads(prev_path.read_text(encoding="utf-8"))
    require(previous.get("status") == "local_checks_passed", "04-2 validation is not complete")
    require(previous.get("output_sha256") == checksum(raw), "04-2 output SHA-256 changed; rerun 04-2 and review first")
    require(previous.get("counts", {}).get("generated_records") == EXPECTED_COUNT, "04-2 report count mismatch")
    rows = [json.loads(line) for line in raw.decode("utf-8-sig").splitlines() if line.strip()]
    require(len(rows) == EXPECTED_COUNT, f"Expected {EXPECTED_COUNT} JSONL records, found {len(rows)}")
    ids = set()
    for row in rows:
        require(isinstance(row, dict), "Record is not an object")
        rid, content, meta = row.get("id"), row.get("text"), row.get("metadata")
        require(isinstance(rid, str) and rid.startswith("champion:"), "Invalid record ID")
        require(rid not in ids, f"Duplicate record ID: {rid}")
        ids.add(rid)
        require(isinstance(content, str) and content.strip(), f"Empty text: {rid}")
        require(isinstance(meta, dict) and meta.get("item_id") == rid, f"Invalid metadata: {rid}")
        require(meta.get("champion_id") == rid.split(":", 1)[1], f"Champion ID mismatch: {rid}")
        require(meta.get("data_version") == previous.get("data_version"), f"Data version mismatch: {rid}")
        require(all(isinstance(v, (str, int, float, bool)) for v in meta.values()), f"Non-scalar Chroma metadata: {rid}")
    return rows, checksum(raw), previous.get("data_version")


def fetch_existing(collection):
    result = collection.get(include=["metadatas", "documents"])
    return {rid: (meta or {}, doc) for rid, meta, doc in zip(result["ids"], result["metadatas"], result["documents"])}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=None, help="LCK_Insight project root")
    parser.add_argument("--verify-only", action="store_true", help="Check an existing index without API calls")
    args = parser.parse_args()
    root = (args.root or Path(__file__).resolve().parent.parent).resolve()
    report_file = root / "reports/04_3_chroma_index_report.json"
    rows, input_hash, data_version = load_documents(root)
    versions, mismatches = package_versions()
    # Missing packages are an explicit failure, never silently substitute alternate versions.
    require(not mismatches, "PDF package version check failed:\n  " + "\n  ".join(mismatches))
    from dotenv import load_dotenv
    import chromadb

    load_dotenv(root / ".env")
    chroma_dir = root / "data/chroma"
    if args.verify_only:
        require(chroma_dir.is_dir(), f"Chroma directory missing: {chroma_dir}")
    else:
        chroma_dir.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(chroma_dir))
    if args.verify_only:
        try:
            collection = client.get_collection(COLLECTION_NAME)
        except Exception as error:
            raise ValueError("RAG 1 collection missing; run indexing first") from error
    else:
        collection = client.get_or_create_collection(
            COLLECTION_NAME,
            metadata={"embedding_model": EMBEDDING_MODEL, "embedding_dimension": EMBEDDING_DIMENSION, "hnsw:space": "cosine"},
        )
    cm = collection.metadata or {}
    require(cm.get("embedding_model") == EMBEDDING_MODEL and cm.get("embedding_dimension") == EMBEDDING_DIMENSION,
            "Existing collection model/dimension differs or is undocumented; stop to prevent mixing vectors")
    existing = fetch_existing(collection)
    expected = {r["id"]: r for r in rows}
    unexpected = sorted(set(existing) - set(expected))
    require(not unexpected, f"Unexpected old IDs found (not deleting automatically): {unexpected[:10]}")
    to_index = []
    unchanged = 0
    for record in rows:
        rid = record["id"]
        digest = checksum(record["text"].encode("utf-8"))
        if rid in existing:
            old_meta, old_doc = existing[rid]
            require(old_meta.get("embedding_model") == EMBEDDING_MODEL,
                    f"Cannot verify stored embedding model for {rid}")
            if old_meta.get("content_sha256") == digest and old_doc == record["text"] and all(old_meta.get(k) == v for k, v in record["metadata"].items()):
                unchanged += 1
                continue
        to_index.append(record)
    if args.verify_only:
        require(not to_index, f"Index differs from 04-2 JSONL for {len(to_index)} records")
    else:
        if to_index:
            gms_key = os.environ.get("GMS_KEY", "").strip()
            require(bool(gms_key), "GMS_KEY missing. Put GMS_KEY in project-root .env (never commit it)")
            base_url = os.environ.get("GMS_BASE_URL", GMS_DEFAULT_BASE_URL).strip()
            require(base_url.startswith("https://gms.ssafy.io/"), "GMS_BASE_URL must point to the SSAFY GMS endpoint")
            from langchain_openai import OpenAIEmbeddings
            # Explicit credentials prevent a stale OPENAI_API_KEY/OPENAI_BASE_URL
            # from accidentally redirecting a GMS request to another provider.
            embedder = OpenAIEmbeddings(
                model=EMBEDDING_MODEL,
                dimensions=EMBEDDING_DIMENSION,
                api_key=gms_key,
                base_url=base_url,
            )
            for start in range(0, len(to_index), 32):
                batch = to_index[start:start + 32]
                texts = [r["text"] for r in batch]
                vectors = embedder.embed_documents(texts)
                require(len(vectors) == len(batch) and all(len(v) == EMBEDDING_DIMENSION for v in vectors), "Embedding dimensionality mismatch")
                coll_metas = [{**r["metadata"], "content_sha256": checksum(r["text"].encode("utf-8")), "embedding_model": EMBEDDING_MODEL} for r in batch]
                collection.upsert(ids=[r["id"] for r in batch], embeddings=vectors, documents=texts, metadatas=coll_metas)
                print(f"[04-3] indexed {min(start + len(batch), len(to_index))}/{len(to_index)}")
    result = fetch_existing(collection)
    matches = all(
        rid in result
        and result[rid][1] == record["text"]
        and result[rid][0].get("content_sha256") == checksum(record["text"].encode("utf-8"))
        and result[rid][0].get("embedding_model") == EMBEDDING_MODEL
        and all(result[rid][0].get(k) == v for k, v in record["metadata"].items())
        for rid, record in expected.items()
    )
    require(collection.count() == EXPECTED_COUNT and matches, "Indexed count/content verification failed")
    # Reopening confirms persistence rather than only an in-process count.
    reopened = chromadb.PersistentClient(path=str(chroma_dir)).get_collection(COLLECTION_NAME)
    require(reopened.count() == EXPECTED_COUNT, "Index not persisted across client reopen")
    report = {
        "stage": "04-3", "status": "local_index_verified", "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "input": "data/processed/04_2_champion_rag1.jsonl", "input_sha256": input_hash,
        "collection": COLLECTION_NAME, "db_path": "data/chroma", "model": EMBEDDING_MODEL,
        "embedding_dimensions": EMBEDDING_DIMENSION, "data_version": data_version,
        "embedding_provider": "SSAFY GMS (OpenAI-compatible)",
        "counts": {"source": len(rows), "before": len(existing), "embedded_and_upserted": 0 if args.verify_only else len(to_index), "unchanged_skipped": unchanged, "after": reopened.count()},
        "checks": {"pdf_dependency_versions": True, "input_sha256": True, "unique_ids": True, "content_matches": matches, "id_count_173": True, "persistent_storage": True, "model_metadata": True},
        "package_versions": versions, "verify_only": args.verify_only,
        "sample": {"id": "champion:Azir", "exists": "champion:Azir" in result},
        "pending": ["Real query similarity relevance not tested yet", "Running twice without new embeddings is confirmed only after a second normal run", "04-4 official document indexing not started"],
    }
    report_file.parent.mkdir(parents=True, exist_ok=True)
    history = []
    if report_file.exists():
        try:
            prior = json.loads(report_file.read_text(encoding="utf-8"))
            if prior.get("stage") == "04-3" and prior.get("collection") == COLLECTION_NAME:
                history = prior.get("run_history", [])
        except (ValueError, OSError):
            pass
    history.append({"at_utc": report["created_at_utc"], **report["counts"], "verify_only": args.verify_only})
    report["run_history"] = history
    report_file.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[04-3] status: {report['status']}")
    print(f"[04-3] before: {len(existing)}, upserted: {report['counts']['embedded_and_upserted']}, skipped: {unchanged}, after: {reopened.count()}")
    print(f"[04-3] collection: {COLLECTION_NAME}; model: {EMBEDDING_MODEL}; dimension: {EMBEDDING_DIMENSION}")
    print(f"[04-3] report: {report_file}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Never print environment variables, authentication headers, or SDK traceback to the console.
        if isinstance(error, (ValueError, OSError, json.JSONDecodeError)):
            print(f"[04-3] FAILED: {error}", file=sys.stderr)
        else:
            print(f"[04-3] FAILED: {type(error).__name__} during dependency/DB/API operation. Check local environment and quota; do not share API key or raw traceback.", file=sys.stderr)
        sys.exit(1)
