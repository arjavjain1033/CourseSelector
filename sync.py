"""Copy a term's course offerings from Purdue.io into MongoDB.

    python sync.py                       every subject, next fall/spring term
    python sync.py --subjects CS MA      only some subjects
    python sync.py --term 202720         a specific term
"""
import argparse
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone

import requests
from pymongo import ReplaceOne

import purdue
from db import db, ensure_indexes

WORKERS = 6  # Purdue.io is a free community service, so keep this modest.


def save(term_code, subject, docs):
    db.offerings.bulk_write([ReplaceOne({"_id": d["_id"]}, d, upsert=True) for d in docs])
    # Drop courses that were cancelled since the last sync.
    db.offerings.delete_many({
        "term": term_code, "subject": subject, "_id": {"$nin": [d["_id"] for d in docs]},
    })


def fetch(term, subject):
    return purdue.offerings(term, subject), purdue.catalog(subject)


def main():
    parser = argparse.ArgumentParser(description="Copy course offerings into MongoDB.")
    parser.add_argument("--term", help="term code, e.g. 202720 (default: next fall/spring)")
    parser.add_argument("--subjects", nargs="+", metavar="SUBJ", help="e.g. CS MA (default: all)")
    args = parser.parse_args()

    ensure_indexes()
    all_terms = purdue.terms()
    if args.term:
        term = next((t for t in all_terms if t["Code"] == args.term), None)
        if not term:
            sys.exit(f"Unknown term {args.term}. Recent: {', '.join(t['Code'] for t in all_terms[-6:])}")
    else:
        term = purdue.next_term(all_terms, date.today().isoformat())

    subjects = sorted(purdue.get("Subjects"), key=lambda s: s["Abbreviation"])
    if args.subjects:
        wanted = {s.upper() for s in args.subjects}
        unknown = wanted - {s["Abbreviation"] for s in subjects}
        if unknown:
            sys.exit(f"Unknown subjects: {', '.join(sorted(unknown))}")
        subjects = [s for s in subjects if s["Abbreviation"] in wanted]

    print(f"Syncing {term['Name']} ({term['Code']}), {len(subjects)} subjects")
    total, failed = 0, []
    with ThreadPoolExecutor(WORKERS) as pool:
        jobs = {pool.submit(fetch, term, s): s["Abbreviation"] for s in subjects}
        for job in as_completed(jobs):
            abbr = jobs[job]
            try:
                docs, catalog = job.result()
            except requests.RequestException as e:
                print(f"  {abbr}: failed ({e})")
                failed.append(abbr)
                continue
            if catalog:
                db.catalog.bulk_write([ReplaceOne({"_id": c["_id"]}, c, upsert=True) for c in catalog])
            if docs:
                save(term["Code"], abbr, docs)
                total += len(docs)
                print(f"  {abbr}: {len(docs)}")

    if total:
        db.terms.replace_one(
            {"_id": term["Code"]},
            {"_id": term["Code"], "name": term["Name"], "syncedAt": datetime.now(timezone.utc)},
            upsert=True,
        )
    print(f"Saved {total} courses.")
    if failed:
        sys.exit(f"Failed, run again with: --subjects {' '.join(failed)}")


if __name__ == "__main__":
    main()
