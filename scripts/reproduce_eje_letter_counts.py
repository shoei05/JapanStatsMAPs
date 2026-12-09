#!/usr/bin/env python3
"""
Reproduce all counts reported in the EJE Letter (v3):
"Making data reuse visible in AI-assisted epidemiology"

Usage:
  python3 reproduce_eje_letter_counts.py /path/to/snapshot_20261208_index.html
"""
import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

EXCLUDED_DOMAIN_LABELS = {"role_absent", "concept_unmapped"}


def normalize_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (title or "").lower())


def main() -> None:
    parser = argparse.ArgumentParser(description="Reproduce EJE Letter v3 counts from JapanStatsMAPs index.html")
    parser.add_argument("index_html", type=Path, help="Path to JapanStatsMAPs index.html snapshot")
    args = parser.parse_args()

    raw_bytes = args.index_html.read_bytes()
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    html = raw_bytes.decode("utf-8")

    data = None
    for script in re.findall(r"<script[^>]*>(.*?)</script>", html, re.S):
        if len(script) > 100000:
            match = re.search(r"(\{.*\})", script, re.S)
            if match:
                data = json.loads(match.group(1))
                break

    if data is None:
        sys.exit("Error: embedded JSON payload not found in index.html")

    raw_papers = data["papers"]

    # Deduplicate exact-title PMC/DOI duplicate pairs, preferring full-text classification inputs and merging sources
    by_title = defaultdict(list)
    for p in raw_papers:
        by_title[normalize_title(p.get("title", ""))].append(p)

    dedup_papers = []
    n_dup_groups = 0
    for _, plist in by_title.items():
        if len(plist) == 1:
            dedup_papers.append(plist[0])
            continue
        n_dup_groups += 1
        plist_sorted = sorted(
            plist,
            key=lambda x: (
                0 if x.get("input_mode") in ("fulltext_methods", "fulltext_body") else 1,
                0 if x.get("doi") else 1,
            ),
        )
        merged = dict(plist_sorted[0])
        merged["sources"] = list(dict.fromkeys(s for x in plist for s in (x.get("sources") or [])))
        dedup_papers.append(merged)

    n_total = len(dedup_papers)
    cls_counts = Counter(p.get("data_class") for p in dedup_papers)
    input_counts = Counter(p.get("input_mode") for p in dedup_papers)
    fulltext_n = input_counts.get("fulltext_methods", 0) + input_counts.get("fulltext_body", 0)

    so = defaultdict(list)
    seo = defaultdict(list)
    for p in dedup_papers:
        od = p.get("outcome_domain")
        ed = p.get("exposure_domain")
        for s in (p.get("sources") or []):
            if od and od not in EXCLUDED_DOMAIN_LABELS:
                so[(s, od)].append(p)
            if (
                ed
                and od
                and ed not in EXCLUDED_DOMAIN_LABELS
                and od not in EXCLUDED_DOMAIN_LABELS
            ):
                seo[(s, ed, od)].append(p)

    so_multi = sum(1 for v in so.values() if len(v) >= 2)
    ab_cross = sum(
        1 for v in seo.values()
        if len(v) >= 2 and {"A", "B"}.issubset({p["data_class"] for p in v})
    )

    print(f"Input file: {args.index_html}")
    print(f"SHA-256:    {sha256}")
    print(f"Raw records: {len(raw_papers)} -> Deduplicated publications: {n_total} ({n_dup_groups} PMC/DOI duplicate pairs merged)")
    print(f"Data class: A={cls_counts['A']}, B={cls_counts['B']}, AB={cls_counts['AB']}")
    print(f"Full-text classifier inputs (fulltext_methods + fulltext_body): {fulltext_n}/{n_total} ({fulltext_n/n_total*100:.1f}%)")
    print(f"Source x outcome_domain (excluding absent/unmapped) with >=2 publications: {so_multi}/{len(so)} ({so_multi/len(so)*100:.1f}%)")
    print(f"Source x exposure_domain x outcome_domain (excluding absent/unmapped) with both A and B: {ab_cross}")


if __name__ == "__main__":
    main()
