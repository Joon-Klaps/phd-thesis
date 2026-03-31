#!/usr/bin/env python

import argparse
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from difflib import SequenceMatcher

import bibtexparser
from Bio import Entrez
from bibtexparser.bwriter import BibTexWriter
from tqdm import tqdm

Entrez.email = os.getenv("ENTREZ_EMAIL", "your.email@example.com")

# Fields we can enrich from PubMed (BibLaTeX-style names for Paperpile compat)
ENRICHABLE_FIELDS = {"doi", "abstract", "journaltitle", "issue", "date"}


def clean_title_for_search(title: str) -> str:
    """Strip BibTeX artifacts from a title to produce clean search text."""
    t = title.replace("{", "").replace("}", "")
    t = t.replace("--", " ")  # BibTeX em-dash
    t = re.sub(r"\\[a-zA-Z]+\s*", " ", t)  # LaTeX commands like \textit
    t = re.sub(r"[^a-zA-Z0-9\s]", " ", t)  # remove remaining punctuation
    t = re.sub(r"\s+", " ", t).strip()
    return t


def extract_first_author_lastname(author_str: str) -> str:
    """Get the last name of the first author from a BibTeX author string."""
    first_author = author_str.split(" and ")[0].strip()
    if "," in first_author:
        return first_author.split(",")[0].strip()
    parts = first_author.split()
    return parts[-1] if parts else ""


def title_similarity(a: str, b: str) -> float:
    """Compare two titles after normalising, returns 0-1 similarity score."""
    norm = lambda s: re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()
    return SequenceMatcher(None, norm(a), norm(b)).ratio()


def search_pubmed(clean_title: str, first_author: str) -> list:
    """Try multiple PubMed search strategies, return deduplicated list of PMIDs."""
    strategies = [
        f"{clean_title}[Title]",
        f"{first_author}[Author] AND {' '.join(clean_title.split()[:6])}[Title]",
    ]

    seen = set()
    all_pmids = []
    for query in strategies:
        handle = Entrez.esearch(db="pubmed", term=query, retmax=3)
        result = Entrez.read(handle)
        handle.close()
        for pmid in result.get("IdList", []):
            if pmid not in seen:
                seen.add(pmid)
                all_pmids.append(pmid)
        time.sleep(0.35)

    return all_pmids


def fetch_pubmed_metadata(pmid: str) -> dict:
    """Fetch publication metadata from PubMed for a single PMID."""
    fetch_handle = Entrez.efetch(
        db="pubmed", id=pmid, rettype="xml", retmode="xml"
    )
    xml_data = fetch_handle.read()
    fetch_handle.close()

    root = ET.fromstring(xml_data)
    article = root.find(".//PubmedArticle")
    if article is None:
        return {}

    metadata = {}

    # Title (for validation)
    title_elem = article.find(".//ArticleTitle")
    if title_elem is not None and title_elem.text:
        metadata["_pubmed_title"] = title_elem.text

    # DOI
    for article_id in article.findall(".//ArticleIdList/ArticleId"):
        if article_id.get("IdType") == "doi":
            metadata["doi"] = article_id.text
            break

    # Abstract
    abstract_texts = article.findall(".//AbstractText")
    if abstract_texts:
        parts = [elem.text for elem in abstract_texts if elem.text]
        if parts:
            metadata["abstract"] = " ".join(parts)

    # Journal title
    journal_title = article.find(".//Journal/Title")
    if journal_title is not None and journal_title.text:
        metadata["journaltitle"] = journal_title.text

    # Issue
    issue = article.find(".//JournalIssue/Issue")
    if issue is not None and issue.text:
        metadata["issue"] = issue.text

    # Date (YYYY or YYYY-MM or YYYY-MM-DD)
    pub_date = article.find(".//JournalIssue/PubDate")
    if pub_date is not None:
        year = pub_date.find("Year")
        month = pub_date.find("Month")
        day = pub_date.find("Day")

        months_map = {
            "Jan": "01", "Feb": "02", "Mar": "03", "Apr": "04",
            "May": "05", "Jun": "06", "Jul": "07", "Aug": "08",
            "Sep": "09", "Oct": "10", "Nov": "11", "Dec": "12",
        }

        if year is not None and year.text:
            date_str = year.text
            if month is not None and month.text:
                m_val = months_map.get(month.text, month.text)
                date_str += f"-{m_val.zfill(2)}"
                if day is not None and day.text:
                    date_str += f"-{day.text.zfill(2)}"
            metadata["date"] = date_str

    return metadata


def entry_is_complete(entry: dict) -> bool:
    """Check if an entry already has all enrichable fields."""
    return all(entry.get(f) for f in ENRICHABLE_FIELDS)


def main():
    parser = argparse.ArgumentParser(
        description="Enrich a .bib file with metadata from PubMed."
    )
    parser.add_argument(
        "input", nargs="?", default="reference.bib", help="Input .bib file"
    )
    parser.add_argument(
        "-o", "--output", default=None,
        help="Output .bib file (default: <input>_fixed.bib)",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Print what would change without writing",
    )
    args = parser.parse_args()

    input_file = args.input
    output_file = args.output or input_file.replace(".bib", "_fixed.bib")

    if not os.path.exists(input_file):
        print(f"Error: {input_file} not found.", file=sys.stderr)
        sys.exit(1)

    print(f"Loading {input_file}...")
    with open(input_file, "r", encoding="utf-8") as f:
        db = bibtexparser.load(f)

    enriched = 0
    skipped = 0
    not_found = 0

    for entry in tqdm(db.entries, desc="Processing entries"):
        key = entry.get("ID", "?")
        raw_title = entry.get("title", "")
        author_str = entry.get("author", "")

        if not raw_title:
            tqdm.write(f"  [{key}] No title, skipping.")
            skipped += 1
            continue

        if entry_is_complete(entry):
            tqdm.write(f"  [{key}] Already complete, skipping.")
            skipped += 1
            continue

        clean_title = clean_title_for_search(raw_title)
        first_author = extract_first_author_lastname(author_str)

        pmids = search_pubmed(clean_title, first_author)

        if not pmids:
            tqdm.write(f"  [{key}] Not found on PubMed.")
            not_found += 1
            time.sleep(0.35)
            continue

        # Try each PMID and validate the title matches
        matched = False
        sim = 0.0
        for pmid in pmids:
            metadata = fetch_pubmed_metadata(pmid)
            time.sleep(0.35)

            pubmed_title = metadata.pop("_pubmed_title", "")
            sim = title_similarity(raw_title, pubmed_title)

            if sim < 0.7:
                continue

            # Only add fields that are missing in the original entry
            added_fields = []
            for field in ENRICHABLE_FIELDS:
                if field in metadata and not entry.get(field):
                    entry[field] = metadata[field]
                    added_fields.append(field)

            if added_fields:
                tqdm.write(f"  [{key}] Added: {', '.join(added_fields)} (PMID {pmid})")
                enriched += 1
            else:
                tqdm.write(f"  [{key}] Matched (PMID {pmid}) but no new fields to add.")
                skipped += 1
            matched = True
            break

        if not matched:
            tqdm.write(f"  [{key}] PubMed results didn't match title (best sim={sim:.2f}).")
            not_found += 1

    print(f"\nSummary: {enriched} enriched, {skipped} skipped, {not_found} not found.")

    if args.dry_run:
        print("Dry run — no file written.")
        return

    writer = BibTexWriter()
    writer.indent = "  "
    with open(output_file, "w", encoding="utf-8") as f:
        bibtexparser.dump(db, f, writer=writer)

    print(f"Written to {output_file}")


if __name__ == "__main__":
    main()
