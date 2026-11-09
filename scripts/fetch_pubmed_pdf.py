#!/usr/bin/env python3
"""
Resolve publications from DOI, title, or a local PDF, save a PDF and extracted
Markdown in data/manuscripts/, and keep manuscript-derived bibliography entries
in sync with allpapers.bib.

Examples:
  python3 scripts/fetch_pubmed_pdf.py 10.1038/srep21977
  python3 scripts/fetch_pubmed_pdf.py --mode title "Spatial and temporal evolution of Lassa virus in the natural host population in Upper Guinea"
    python3 scripts/fetch_pubmed_pdf.py "data/manuscripts/Garry 2022 - Lassa fever - the road ahead.pdf"
    python3 scripts/fetch_pubmed_pdf.py ./data/manuscripts/*.pdf
  python3 scripts/fetch_pubmed_pdf.py --batch data/manuscripts/import-list.txt
"""

from __future__ import annotations

import html
import logging
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata
import warnings
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import urljoin

import requests
import rich_click as click
from bs4 import BeautifulSoup
from rich.console import Console
from rich.logging import RichHandler
from rich.panel import Panel
from rich.table import Table

try:
    from pypdf import PdfReader
    from pypdf.generic import ArrayObject, IndirectObject, NameObject
except ImportError as exc:
    raise SystemExit(
        "Missing dependency 'pypdf'. Install it in the thesis virtualenv before running this script."
    ) from exc


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT_DIR = REPO_ROOT / "data" / "manuscripts"
MANUSCRIPT_BIB_PATH = DEFAULT_OUTPUT_DIR / "manuscripts.bib"
COMBINE_REFERENCES_SCRIPT = REPO_ROOT / "scripts" / "combine-references.py"
ALLPAPERS_PATH = REPO_ROOT / "allpapers.bib"
CACHED_PDF_COMMENT_PREFIX = "% cached-pdf: "
MANUSCRIPT_BIB_HEADER = "% Manuscripts imported by scripts/fetch_pubmed_pdf.py"
ENTREZ_EMAIL = os.environ.get("ENTREZ_EMAIL")
PUBMED_SEARCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
PUBMED_FETCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
EUROPE_PMC_SEARCH_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
# PMC Cloud Service: NCBI's open S3 bucket with the PDF, XML and text of every article PMC may redistribute (open-access subset and author manuscripts). It is the only PMC route a script can still use; the PDF links on pmc.ncbi.nlm.nih.gov and europepmc.org now sit behind a reCAPTCHA or Cloudflare browser challenge.
PMC_CLOUD_URL = "https://pmc-oa-opendata.s3.amazonaws.com"
S3_XML_NAMESPACE = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}
CROSSREF_WORKS_URL = "https://api.crossref.org/works"
TOOL_NAME = "phd-thesis-pubmed-fetcher"
USER_AGENT = f"{TOOL_NAME}/1.1 (+https://github.com/Joon-Klaps/phd-thesis)"
DOI_PATTERN = re.compile(r"10\.\d{4,9}/\S+$", re.IGNORECASE)
NON_ALNUM_PATTERN = re.compile(r"[^a-z0-9]+")
BAD_FILENAME_CHARS_PATTERN = re.compile(r"[<>:\"/\\|?*\x00-\x1f]+")
MULTISPACE_PATTERN = re.compile(r"\s+")
FIELD_BRACED_PATTERN = r"\{([^\n{}]+)\}"
FIELD_QUOTED_PATTERN = r'"([^\n"]+)"'
GENERIC_PDF_TITLES = {
    "untitled",
    "untitled document",
    "default",
}
TITLE_STOPWORDS = {
    "a",
    "an",
    "and",
    "for",
    "from",
    "in",
    "of",
    "on",
    "or",
    "the",
    "through",
    "to",
    "with",
}
TITLE_NOISE_PREFIXES = (
    "doi",
    "http",
    "www.",
    "received",
    "accepted",
    "published",
    "correspondence",
    "email",
    "open access",
)
TITLE_NOISE_FRAGMENTS = (
    "creativecommons",
    "license",
    "copyright",
    "supplementary",
)

LOGGER = logging.getLogger("fetch_pubmed_pdf")
console = Console(stderr=True)
LAST_NCBI_REQUEST_AT = 0.0


@dataclass(slots=True)
class ArticleRecord:
    pmid: str
    title: str
    abstract: str
    doi: str | None
    pmcid: str | None
    journal: str | None
    year: str | None
    authors: list[str]
    lead_author_surname: str | None
    volume: str | None = None
    number: str | None = None
    pages: str | None = None
    publisher: str | None = None
    bib_authors: list[str] = field(default_factory=list)


@dataclass(slots=True)
class InputItem:
    raw_value: str
    mode: str
    path: Path | None = None
    source_label: str | None = None


@dataclass(slots=True)
class BibState:
    keys: set[str] = field(default_factory=set)
    dois: set[str] = field(default_factory=set)
    pmids: set[str] = field(default_factory=set)
    pmcids: set[str] = field(default_factory=set)
    cached_pdf_names: set[str] = field(default_factory=set)
    pmid_to_key: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class ProcessResult:
    success: bool
    bib_added: bool = False
    pdf_downloaded: bool = False
    citation_key: str | None = None


def build_parser() -> None:  # kept for import compatibility — CLI is now handled by click
    pass  # noqa: PIE790


def _print_summary(
    total: int,
    full_success: int,
    citation_only: int,
    failures: int,
    new_keys: list[str],
    combine_output: str,
    existing_keys: list[str] | None = None,
) -> None:
    table = Table(show_header=False, box=None, padding=(0, 2))
    table.add_column("Label", style="bold")
    table.add_column("Value")

    table.add_row("Processed", str(total))
    if full_success:
        table.add_row("[green]Full success[/green]", f"{full_success}  (PDF + citation)")
    if citation_only:
        table.add_row("[yellow]Citation only[/yellow]", f"{citation_only}  (PDF unavailable, citation saved)")
    if failures:
        table.add_row("[red]Failed[/red]", str(failures))

    console.print()
    console.print(Panel(table, title="[bold]Summary[/bold]", border_style="blue", padding=(0, 1)))

    if new_keys:
        console.print()
        console.print("[bold]New entries added to library:[/bold]")
        for key in new_keys:
            console.print(f"  [cyan]•[/cyan] {key}")

    if existing_keys:
        console.print()
        console.print("[bold]Already in library:[/bold]")
        for key in existing_keys:
            console.print(f"  [dim]•[/dim] {key}")

    if combine_output:
        console.print()
        console.print(
            Panel(
                combine_output,
                title=f"[bold]{ALLPAPERS_PATH.relative_to(REPO_ROOT)}[/bold]",
                border_style="green" if not failures else "yellow",
                padding=(0, 1),
            )
        )


@click.command(
    context_settings={"help_option_names": ["-h", "--help"]},
    epilog=(
        "Examples:\n\n"
        "  python scripts/fetch_pubmed_pdf.py 10.1038/srep21977\n\n"
        "  python scripts/fetch_pubmed_pdf.py --mode title 'Spatial and temporal evolution of Lassa virus'\n\n"
        "  python scripts/fetch_pubmed_pdf.py data/manuscripts/*.pdf\n\n"
        "  python scripts/fetch_pubmed_pdf.py --batch data/manuscripts/import-list.txt"
    ),
)
@click.argument("queries", nargs=-1)
@click.option(
    "--batch",
    type=click.Path(path_type=Path),
    default=None,
    help="Text file with one DOI, title, or PDF path per line. Blank lines and # comments are ignored.",
)
@click.option(
    "--mode",
    type=click.Choice(["auto", "doi", "title", "pdf"]),
    default="auto",
    show_default=True,
    help="Treat the input as a DOI, title, PDF, or auto-detect it.",
)
@click.option(
    "--output-dir",
    type=click.Path(path_type=Path),
    default=str(DEFAULT_OUTPUT_DIR),
    show_default=True,
    help="Directory for the saved PDF and extracted Markdown file.",
)
@click.option(
    "--timeout",
    type=float,
    default=30.0,
    show_default=True,
    help="HTTP timeout in seconds.",
)
@click.option(
    "--verbose", "-v",
    is_flag=True,
    help="Print more progress details while resolving and downloading.",
)
@click.option(
    "--reeval",
    is_flag=True,
    default=False,
    help="Re-fetch PubMed metadata for all entries in manuscripts.bib and fill in missing fields (volume, number, pages, publisher).",
)
def main(
    queries: tuple[str, ...],
    batch: Path | None,
    mode: str,
    output_dir: Path,
    timeout: float,
    verbose: bool,
    reeval: bool,
) -> None:
    """Resolve publications from DOI, title, or local PDF, save PDF and Markdown, and update bibliography."""
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(message)s",
        datefmt="[%X]",
        handlers=[RichHandler(console=console, show_path=False, rich_tracebacks=True)],
    )
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("requests").setLevel(logging.WARNING)

    session = build_session()

    if reeval:
        if queries or batch:
            console.print("[red]Error:[/red] --reeval cannot be combined with queries or --batch.")
            raise SystemExit(1)
        patched = reeval_manuscripts_bib(session, email=ENTREZ_EMAIL, timeout=timeout)
        if patched:
            try:
                combine_output = refresh_allpapers()
                LOGGER.info("Updated %s", ALLPAPERS_PATH.relative_to(REPO_ROOT))
                if combine_output:
                    console.print(Panel(
                        combine_output,
                        title=f"[bold]{ALLPAPERS_PATH.relative_to(REPO_ROOT)}[/bold]",
                        border_style="green",
                        padding=(0, 1),
                    ))
            except RuntimeError as exc:
                LOGGER.error("%s", exc)
                raise SystemExit(1)
        raise SystemExit(0)

    try:
        items = load_input_items(list(queries), batch, explicit_mode=mode)
    except (ValueError, FileNotFoundError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise SystemExit(1)

    if not items:
        console.print("[red]Error:[/red] No inputs were found to process.")
        raise SystemExit(1)

    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    bib_state = load_bib_state([ALLPAPERS_PATH, MANUSCRIPT_BIB_PATH])
    backfilled = backfill_processed_output_cache(output_dir, bib_state)
    if backfilled:
        LOGGER.info(
            "Backfilled %d processed PDF filename(s) into %s",
            backfilled,
            MANUSCRIPT_BIB_PATH.relative_to(REPO_ROOT),
        )

    full_successes = 0
    citation_only = 0
    failures = 0
    new_keys: list[str] = []
    existing_keys: list[str] = []

    for item in items:
        result = process_item(
            item,
            session=session,
            output_dir=output_dir,
            email=ENTREZ_EMAIL,
            timeout=timeout,
            bib_state=bib_state,
        )
        if result.success:
            if result.pdf_downloaded:
                full_successes += 1
            else:
                citation_only += 1
        else:
            failures += 1
        if result.citation_key:
            if result.bib_added:
                new_keys.append(result.citation_key)
            else:
                existing_keys.append(result.citation_key)

    # Always regenerate allpapers.bib so it stays in sync.
    combine_output = ""
    try:
        combine_output = refresh_allpapers()
        LOGGER.info("Updated %s", ALLPAPERS_PATH.relative_to(REPO_ROOT))
    except RuntimeError as exc:
        LOGGER.error("%s", exc)
        raise SystemExit(1)

    _print_summary(len(items), full_successes, citation_only, failures, new_keys, combine_output, existing_keys)
    raise SystemExit(1 if failures else 0)


def build_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/html, application/pdf;q=0.9, */*;q=0.8",
        }
    )
    return session


def pace_ncbi_requests(url: str) -> None:
    global LAST_NCBI_REQUEST_AT

    if "eutils.ncbi.nlm.nih.gov" not in url:
        return

    minimum_interval = 0.4
    now = time.monotonic()
    sleep_for = minimum_interval - (now - LAST_NCBI_REQUEST_AT)
    if sleep_for > 0:
        time.sleep(sleep_for)
    LAST_NCBI_REQUEST_AT = time.monotonic()


def retry_delay(response: requests.Response | None, attempt: int) -> float:
    if response is not None:
        retry_after = response.headers.get("Retry-After")
        if retry_after:
            try:
                return max(float(retry_after), 1.0)
            except ValueError:
                pass
    return float(min(2**attempt, 8))


def get_with_retry(
    session: requests.Session,
    url: str,
    *,
    timeout: float,
    params: dict[str, str] | None = None,
    allow_redirects: bool = True,
    attempts: int = 4,
) -> requests.Response:
    last_exception: requests.RequestException | None = None

    for attempt in range(1, attempts + 1):
        pace_ncbi_requests(url)
        try:
            response = session.get(
                url,
                params=params,
                timeout=timeout,
                allow_redirects=allow_redirects,
            )
        except requests.RequestException as exc:
            last_exception = exc
            if attempt == attempts:
                raise
            delay = retry_delay(None, attempt)
            LOGGER.warning("Request failed for %s; retrying in %.1fs", url, delay)
            time.sleep(delay)
            continue

        if response.status_code == 429:
            if attempt == attempts:
                response.raise_for_status()
            delay = retry_delay(response, attempt)
            LOGGER.warning("Rate limited by %s; retrying in %.1fs", url, delay)
            time.sleep(delay)
            continue

        if 500 <= response.status_code < 600 and attempt < attempts:
            delay = retry_delay(response, attempt)
            LOGGER.warning("Server error from %s; retrying in %.1fs", url, delay)
            time.sleep(delay)
            continue

        response.raise_for_status()
        return response

    assert last_exception is not None
    raise last_exception


def resolve_path(raw_value: str, base_dir: Path) -> Path:
    candidate = Path(raw_value).expanduser()
    if not candidate.is_absolute():
        candidate = (base_dir / candidate).resolve()
    else:
        candidate = candidate.resolve()
    return candidate


def infer_mode(raw_value: str, mode: str, *, base_dir: Path) -> tuple[str, Path | None]:
    if mode == "pdf":
        return mode, resolve_path(raw_value, base_dir)

    candidate_path = resolve_path(raw_value, base_dir)
    if mode == "auto" and candidate_path.exists() and candidate_path.is_file() and candidate_path.suffix.lower() == ".pdf":
        return "pdf", candidate_path

    if mode == "auto":
        return ("doi" if DOI_PATTERN.fullmatch(raw_value.strip()) else "title"), None

    return mode, None


def parse_input_item(raw_value: str, *, explicit_mode: str, base_dir: Path, source_label: str | None) -> InputItem:
    stripped = raw_value.strip()
    prefixed = re.match(r"^(doi|title|pdf)\s*:\s*(.+)$", stripped, re.IGNORECASE)
    if explicit_mode == "auto" and prefixed:
        mode = prefixed.group(1).lower()
        value = prefixed.group(2).strip()
    else:
        mode = explicit_mode
        value = stripped

    resolved_mode, path = infer_mode(value, mode, base_dir=base_dir)
    return InputItem(raw_value=value, mode=resolved_mode, path=path, source_label=source_label)


def load_input_items(queries: list[str], batch_file: Path | None, *, explicit_mode: str) -> list[InputItem]:
    if bool(queries) == bool(batch_file):
        raise ValueError("Provide one or more queries or --batch, but not both.")

    if queries:
        return [
            parse_input_item(query, explicit_mode=explicit_mode, base_dir=Path.cwd(), source_label=None)
            for query in queries
        ]

    assert batch_file is not None
    resolved_batch_file = resolve_path(str(batch_file), Path.cwd())
    if not resolved_batch_file.exists():
        raise FileNotFoundError(f"Batch file not found: {resolved_batch_file}")

    items: list[InputItem] = []
    for line_number, line in enumerate(resolved_batch_file.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        items.append(
            parse_input_item(
                stripped,
                explicit_mode=explicit_mode,
                base_dir=resolved_batch_file.parent,
                source_label=f"{resolved_batch_file}:{line_number}",
            )
        )
    return items


def ncbi_params(email: str | None, **extra: str) -> dict[str, str]:
    params = {"tool": TOOL_NAME, **extra}
    if email:
        params["email"] = email
    return params


def normalize_title(text: str) -> str:
    normalized = NON_ALNUM_PATTERN.sub(" ", text.lower())
    return " ".join(normalized.split())


def clean_text(text: str) -> str:
    cleaned = html.unescape(text or "")
    cleaned = cleaned.replace("\xa0", " ")
    cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def sanitize_filename(text: str, max_length: int = 160) -> str:
    translation = str.maketrans(
        {
            "/": " - ",
            "\\": " - ",
            ":": " - ",
            "\n": " ",
            "\t": " ",
        }
    )
    candidate = text.translate(translation)
    candidate = BAD_FILENAME_CHARS_PATTERN.sub("", candidate)
    candidate = MULTISPACE_PATTERN.sub(" ", candidate).strip(" .")
    if len(candidate) > max_length:
        candidate = candidate[:max_length].rstrip(" .")
    return candidate or "publication"


def normalize_filename_key(name: str) -> str:
    return name.strip().casefold()


def unique_strings(values: list[str], *, normalizer=clean_text) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for value in values:
        normalized = normalizer(value)
        if not normalized:
            continue
        marker = normalized.lower()
        if marker in seen:
            continue
        seen.add(marker)
        unique.append(value)
    return unique


def unique_urls(urls: list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for url in urls:
        if not url or url in seen:
            continue
        seen.add(url)
        deduped.append(url)
    return deduped


def esearch_pubmed(
    session: requests.Session,
    term: str,
    *,
    email: str | None,
    timeout: float,
    retmax: int = 10,
) -> list[str]:
    response = get_with_retry(
        session,
        PUBMED_SEARCH_URL,
        params=ncbi_params(
            email,
            db="pubmed",
            retmode="json",
            term=term,
            retmax=str(retmax),
        ),
        timeout=timeout,
    )
    payload = response.json()
    return payload.get("esearchresult", {}).get("idlist", [])


def fetch_pubmed_records(
    session: requests.Session,
    pmids: list[str],
    *,
    email: str | None,
    timeout: float,
) -> list[ArticleRecord]:
    if not pmids:
        return []

    response = get_with_retry(
        session,
        PUBMED_FETCH_URL,
        params=ncbi_params(
            email,
            db="pubmed",
            id=",".join(pmids),
            retmode="xml",
        ),
        timeout=timeout,
    )
    root = ET.fromstring(response.content)

    records: list[ArticleRecord] = []
    for article in root.findall("PubmedArticle"):
        record = parse_pubmed_article(article)
        if record:
            records.append(record)
    return records


def parse_pubmed_article(article: ET.Element) -> ArticleRecord | None:
    pmid = article.findtext("./MedlineCitation/PMID")
    title_element = article.find("./MedlineCitation/Article/ArticleTitle")
    if not pmid or title_element is None:
        return None

    title = clean_text("".join(title_element.itertext()))
    abstract_parts: list[str] = []
    for abstract_node in article.findall("./MedlineCitation/Article/Abstract/AbstractText"):
        label = abstract_node.attrib.get("Label") or abstract_node.attrib.get("NlmCategory")
        text = clean_text("".join(abstract_node.itertext()))
        if not text:
            continue
        if label:
            abstract_parts.append(f"{label}: {text}")
        else:
            abstract_parts.append(text)
    abstract = "\n\n".join(abstract_parts)

    doi: str | None = None
    pmcid: str | None = None
    for identifier in article.findall("./PubmedData/ArticleIdList/ArticleId"):
        id_type = (identifier.attrib.get("IdType") or "").lower()
        value = clean_text("".join(identifier.itertext()))
        if id_type == "doi" and value:
            doi = value
        elif id_type == "pmc" and value:
            pmcid = value if value.startswith("PMC") else f"PMC{value}"

    journal = clean_text(article.findtext("./MedlineCitation/Article/Journal/Title") or "") or None
    year = extract_publication_year(article)
    authors, bib_authors, lead_author_surname = extract_authors(article)
    volume = clean_text(article.findtext("./MedlineCitation/Article/Journal/JournalIssue/Volume") or "") or None
    number = clean_text(article.findtext("./MedlineCitation/Article/Journal/JournalIssue/Issue") or "") or None
    pages = clean_text(article.findtext("./MedlineCitation/Article/Pagination/MedlinePgn") or "") or None

    return ArticleRecord(
        pmid=pmid,
        title=title,
        abstract=abstract,
        doi=doi,
        pmcid=pmcid,
        journal=journal,
        year=year,
        authors=authors,
        bib_authors=bib_authors,
        lead_author_surname=lead_author_surname,
        volume=volume,
        number=number,
        pages=pages,
    )


def extract_publication_year(article: ET.Element) -> str | None:
    year_candidates = [
        article.findtext("./MedlineCitation/Article/Journal/JournalIssue/PubDate/Year"),
        article.findtext("./MedlineCitation/Article/ArticleDate/Year"),
        article.findtext("./PubmedData/History/PubMedPubDate[@PubStatus='pubmed']/Year"),
    ]
    for candidate in year_candidates:
        if candidate and candidate.isdigit():
            return candidate

    medline_date = article.findtext("./MedlineCitation/Article/Journal/JournalIssue/PubDate/MedlineDate")
    if medline_date:
        match = re.search(r"\b(19|20)\d{2}\b", medline_date)
        if match:
            return match.group(0)
    return None


def extract_authors(article: ET.Element) -> tuple[list[str], list[str], str | None]:
    """Return display names, BibTeX names and the lead surname.

    The BibTeX names are unambiguous for the bibliography style: "Surname, Forename" for people, and a braced name for a collective author so that it is never split into forename and surname.
    """
    authors: list[str] = []
    bib_authors: list[str] = []
    lead_author_surname: str | None = None

    for author_node in article.findall("./MedlineCitation/Article/AuthorList/Author"):
        collective_name = clean_text(author_node.findtext("CollectiveName") or "")
        if collective_name:
            authors.append(collective_name)
            bib_authors.append("{" + bibtex_escape(collective_name) + "}")
            if lead_author_surname is None:
                lead_author_surname = collective_name
            continue

        surname = clean_text(author_node.findtext("LastName") or "")
        fore_name = clean_text(author_node.findtext("ForeName") or "")
        initials = clean_text(author_node.findtext("Initials") or "")

        if surname and fore_name:
            authors.append(f"{fore_name} {surname}")
            bib_authors.append(f"{bibtex_escape(surname)}, {bibtex_escape(fore_name)}")
        elif surname and initials:
            authors.append(f"{initials} {surname}")
            bib_authors.append(f"{bibtex_escape(surname)}, {bibtex_escape(initials)}")
        elif surname:
            authors.append(surname)
            bib_authors.append("{" + bibtex_escape(surname) + "}")

        if lead_author_surname is None and surname:
            lead_author_surname = surname

    return authors, bib_authors, lead_author_surname


def choose_best_record(records: list[ArticleRecord], query: str, mode: str) -> ArticleRecord | None:
    if not records:
        return None

    if mode == "doi":
        # Only an exact DOI match counts: the free-text fallback search returns unrelated papers for a DOI PubMed does not hold.
        query_lower = query.lower().strip()
        for record in records:
            if record.doi and record.doi.lower() == query_lower:
                return record
        return None

    normalized_query = normalize_title(query)
    scored: list[tuple[float, bool, ArticleRecord]] = []
    for record in records:
        normalized_title = normalize_title(record.title)
        score = SequenceMatcher(None, normalized_query, normalized_title).ratio()
        exact = normalized_query == normalized_title
        scored.append((score, exact, record))

    scored.sort(key=lambda item: (item[1], item[0]), reverse=True)
    best_score, exact_match, best_record = scored[0]
    if exact_match or best_score >= 0.80:
        return best_record
    return None


def resolve_article(
    session: requests.Session,
    query: str,
    *,
    mode: str,
    email: str | None,
    timeout: float,
) -> ArticleRecord | None:
    search_terms: list[str]
    if mode == "doi":
        search_terms = [
            f'"{query}"[AID]',
            f'"{query}"[DOI]',
            query,
        ]
    else:
        search_terms = [
            f'"{query}"[Title]',
            query,
        ]

    for term in search_terms:
        pmids = esearch_pubmed(
            session,
            term,
            email=email,
            timeout=timeout,
            retmax=10,
        )
        if not pmids:
            continue

        records = fetch_pubmed_records(
            session,
            pmids,
            email=email,
            timeout=timeout,
        )
        best = choose_best_record(records, query, mode)
        if best is None:
            continue

        if mode == "title" and normalize_title(best.title) != normalize_title(query):
            warnings.warn(
                f"Using the closest PubMed title match: '{best.title}' (PMID {best.pmid}).",
                stacklevel=2,
            )
        return best

    return None


def europe_pmc_results(
    session: requests.Session,
    query: str,
    *,
    timeout: float,
) -> list[dict]:
    response = get_with_retry(
        session,
        EUROPE_PMC_SEARCH_URL,
        params={
            "query": query,
            "format": "json",
            "pageSize": "1",
            "resultType": "core",
        },
        timeout=timeout,
    )
    payload = response.json()
    return payload.get("resultList", {}).get("result", [])


def discover_pmc_cloud_pdf_urls(
    session: requests.Session,
    record: ArticleRecord,
    *,
    timeout: float,
) -> list[str]:
    if not record.pmcid:
        return []

    # Each article version is a folder named PMC<id>.<version>/; the trailing dot keeps PMC123 from matching PMC1234.
    response = get_with_retry(
        session,
        PMC_CLOUD_URL,
        params={"list-type": "2", "prefix": f"{record.pmcid}."},
        timeout=timeout,
    )
    keys = [key.text or "" for key in ET.fromstring(response.content).findall("s3:Contents/s3:Key", S3_XML_NAMESPACE)]

    # Author manuscripts come as XML and text only, so an article in the bucket can still lack a PDF.
    pdf_pattern = re.compile(rf"^{re.escape(record.pmcid)}\.(\d+)/{re.escape(record.pmcid)}\.\1\.pdf$")
    versions = [(int(match.group(1)), key) for key in keys if (match := pdf_pattern.match(key))]
    if not versions:
        return []

    _, latest_key = max(versions)
    return [f"{PMC_CLOUD_URL}/{latest_key}"]


def discover_europe_pmc_pdf_urls(
    session: requests.Session,
    record: ArticleRecord,
    *,
    timeout: float,
) -> list[str]:
    queries: list[str] = [f"EXT_ID:{record.pmid} AND SRC:MED"]
    if record.doi:
        queries.append(f'DOI:"{record.doi}"')

    for query in queries:
        results = europe_pmc_results(session, query, timeout=timeout)
        if not results:
            continue

        result = results[0]
        urls: list[str] = []
        full_text_url_list = result.get("fullTextUrlList") or {}
        full_text_urls = full_text_url_list.get("fullTextUrl", [])
        for entry in full_text_urls:
            url = entry.get("url")
            document_style = (entry.get("documentStyle") or "").lower()
            availability_code = (entry.get("availabilityCode") or "").upper()
            if url and document_style == "pdf" and availability_code in {"OA", "F"}:
                urls.append(url)

        pmcid = result.get("pmcid") or record.pmcid
        if pmcid:
            urls.append(f"https://europepmc.org/articles/{pmcid}?pdf=render")
        return unique_urls(urls)

    if record.pmcid:
        return [f"https://europepmc.org/articles/{record.pmcid}?pdf=render"]
    return []


def discover_doi_pdf_urls(
    session: requests.Session,
    doi: str,
    *,
    timeout: float,
) -> list[str]:
    response = get_with_retry(
        session,
        f"https://doi.org/{doi}",
        allow_redirects=True,
        timeout=timeout,
    )

    payload = response.content
    content_type = (response.headers.get("content-type") or "").lower()
    if "application/pdf" in content_type or payload.startswith(b"%PDF-"):
        return [response.url]

    soup = BeautifulSoup(response.text, "html.parser")
    urls: list[str] = []
    meta_names = {
        "citation_pdf_url",
        "dc.identifier.pdf",
        "eprints.document_url",
        "pdf_url",
    }

    def attribute_text(value: object) -> str:
        return value if isinstance(value, str) else ""

    for meta_tag in soup.find_all("meta"):
        content = attribute_text(meta_tag.get("content"))
        if not content:
            continue
        names = {
            attribute_text(meta_tag.get("name")).lower(),
            attribute_text(meta_tag.get("property")).lower(),
            attribute_text(meta_tag.get("itemprop")).lower(),
        }
        if names & meta_names:
            urls.append(urljoin(response.url, content))

    for link in soup.find_all("a", href=True):
        href = urljoin(response.url, attribute_text(link.get("href")))
        text = " ".join(link.stripped_strings).lower()
        href_lower = href.lower()
        if ".pdf" in href_lower or text == "pdf" or "download pdf" in text:
            urls.append(href)

    return unique_urls(urls)


def discover_pdf_urls(
    session: requests.Session,
    record: ArticleRecord,
    *,
    timeout: float,
) -> list[str]:
    urls: list[str] = []
    try:
        urls.extend(discover_pmc_cloud_pdf_urls(session, record, timeout=timeout))
    except (requests.RequestException, ET.ParseError) as exc:
        LOGGER.debug("PMC Cloud Service PDF discovery failed: %s", exc)
    urls.extend(discover_europe_pmc_pdf_urls(session, record, timeout=timeout))
    if record.doi:
        try:
            urls.extend(discover_doi_pdf_urls(session, record.doi, timeout=timeout))
        except requests.RequestException as exc:
            LOGGER.debug("DOI landing-page PDF discovery failed: %s", exc)
    return unique_urls(urls)


def download_pdf(
    session: requests.Session,
    candidate_urls: list[str],
    pdf_path: Path,
    *,
    timeout: float,
) -> str | None:
    for url in candidate_urls:
        try:
            response = get_with_retry(
                session,
                url,
                allow_redirects=True,
                timeout=max(timeout, 60.0),
            )
        except requests.RequestException as exc:
            LOGGER.debug("Skipping %s: %s", url, exc)
            continue

        content_type = (response.headers.get("content-type") or "").lower()
        payload = response.content
        if "application/pdf" not in content_type and not payload.startswith(b"%PDF-"):
            LOGGER.debug("Skipping %s: response was not a PDF", url)
            continue

        pdf_path.write_bytes(payload)
        return response.url

    return None


def looks_like_title_candidate(text: str) -> bool:
    candidate = clean_text(text)
    if len(candidate) < 20 or len(candidate) > 240:
        return False

    lower = candidate.lower()
    if lower in {"abstract", "introduction"} | GENERIC_PDF_TITLES:
        return False
    if any(lower.startswith(prefix) for prefix in TITLE_NOISE_PREFIXES):
        return False
    if any(fragment in lower for fragment in TITLE_NOISE_FRAGMENTS):
        return False

    alpha_chars = sum(character.isalpha() for character in candidate)
    digit_chars = sum(character.isdigit() for character in candidate)
    if alpha_chars < 12 or digit_chars > alpha_chars // 2:
        return False

    return True


def filename_title_candidates(pdf_path: Path) -> list[str]:
    stem = MULTISPACE_PATTERN.sub(" ", pdf_path.stem.replace("_", " ")).strip()
    stripped_stem = re.sub(r"^.*?\b(?:19|20)\d{2}\b\s*-\s*", "", stem).strip()
    stripped_stem = re.sub(r"^[^-]+\s*-\s*", "", stripped_stem).strip()
    candidates = [stem]
    if stripped_stem and stripped_stem != stem:
        candidates.append(stripped_stem)
    return unique_strings(candidates)


def extract_title_candidates_from_page(first_page_text: str) -> list[str]:
    raw_lines = [clean_text(line) for line in first_page_text.splitlines()]
    lines = [line for line in raw_lines if line]
    title_zone: list[str] = []
    for line in lines[:20]:
        if line.lower().startswith("abstract"):
            break
        title_zone.append(line)

    candidates: list[str] = []
    max_index = min(8, len(title_zone))
    for start in range(max_index):
        for window_size in (3, 2, 1):
            window = title_zone[start : start + window_size]
            if len(window) != window_size:
                continue
            candidate = clean_text(" ".join(window))
            if looks_like_title_candidate(candidate):
                candidates.append(candidate)

    return unique_strings(candidates, normalizer=normalize_title)


def resolve_font_widths(page) -> None:
    """Replace indirect references inside each font's /Widths array by their values.

    The PDF specification allows the entries of /Widths to be indirect references, and some publishers (J Virol, via Antenna House) write them that way. pypdf then sums a float and an IndirectObject and raises a TypeError while extracting text from the page.
    """
    fonts = page.get("/Resources", {}).get_object().get("/Font")
    if fonts is None:
        return
    for font_ref in fonts.get_object().values():
        font = font_ref.get_object()
        widths = font.get("/Widths")
        if widths is None:
            continue
        widths = widths.get_object()
        if any(isinstance(width, IndirectObject) for width in widths):
            font[NameObject("/Widths")] = ArrayObject([width.get_object() for width in widths])


def extract_page_text(page, page_number: int) -> str:
    try:
        return clean_text(page.extract_text() or "")
    except TypeError:
        resolve_font_widths(page)
    try:
        return clean_text(page.extract_text() or "")
    except Exception as exc:  # noqa: BLE001
        warnings.warn(f"Skipped page {page_number}: text extraction failed ({exc})", stacklevel=1)
        return ""


def extract_pdf_text_and_title_candidates(pdf_path: Path) -> tuple[str, list[str], str | None]:
    reader = PdfReader(str(pdf_path))
    page_sections: list[str] = []
    first_page_text = ""
    metadata_title = clean_text(getattr(reader.metadata, "title", "") or "")

    for page_number, page in enumerate(reader.pages, start=1):
        page_text = extract_page_text(page, page_number)
        if page_number == 1:
            first_page_text = page_text
        if page_text:
            page_sections.append(f"## Page {page_number}\n\n{page_text}")

    candidates: list[str] = []
    if looks_like_title_candidate(metadata_title):
        candidates.append(metadata_title)
    candidates.extend(filename_title_candidates(pdf_path))
    candidates.extend(extract_title_candidates_from_page(first_page_text))

    return "\n\n".join(page_sections).strip(), unique_strings(candidates, normalizer=normalize_title), metadata_title or None


def build_output_stem(record: ArticleRecord) -> str:
    lead_author = record.lead_author_surname or "Unknown"
    year = record.year or "n.d."
    return sanitize_filename(f"{lead_author} {year} - {record.title}")


def extract_bib_entries(text: str) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    index = 0
    length = len(text)

    while index < length:
        at_match = re.search(r"@\s*(\w+)\s*[{(]", text[index:])
        if not at_match:
            break

        entry_type = at_match.group(1).lower()
        start = index + at_match.start()
        open_delimiter_index = index + at_match.end() - 1
        if entry_type in {"comment", "preamble", "string"}:
            index = open_delimiter_index + 1
            continue

        open_char = text[open_delimiter_index]
        close_char = "}" if open_char == "{" else ")"
        depth = 1
        cursor = open_delimiter_index + 1
        while cursor < length and depth > 0:
            if text[cursor] == open_char:
                depth += 1
            elif text[cursor] == close_char:
                depth -= 1
            cursor += 1

        entry_text = text[start:cursor]
        key_match = re.match(r"@\s*\w+\s*[{(]\s*([^,\s]+)", entry_text)
        if key_match:
            entries.append((key_match.group(1).strip(), entry_text))
        index = cursor

    return entries


def extract_simple_bib_field(entry_text: str, field_name: str) -> str | None:
    patterns = [
        re.compile(rf"^\s*{re.escape(field_name)}\s*=\s*{FIELD_BRACED_PATTERN}", re.IGNORECASE | re.MULTILINE),
        re.compile(rf"^\s*{re.escape(field_name)}\s*=\s*{FIELD_QUOTED_PATTERN}", re.IGNORECASE | re.MULTILINE),
    ]
    for pattern in patterns:
        match = pattern.search(entry_text)
        if match:
            return clean_text(match.group(1))
    return None


def extract_cached_pdf_names(text: str) -> set[str]:
    cached_names: set[str] = set()
    for line in text.splitlines():
        if not line.startswith(CACHED_PDF_COMMENT_PREFIX):
            continue
        pdf_name = line[len(CACHED_PDF_COMMENT_PREFIX) :].strip()
        if pdf_name:
            cached_names.add(normalize_filename_key(pdf_name))
    return cached_names


def load_bib_state(paths: list[Path]) -> BibState:
    state = BibState()
    for path in paths:
        if not path.exists():
            continue
        content = path.read_text(encoding="utf-8", errors="replace")
        state.cached_pdf_names.update(extract_cached_pdf_names(content))
        for key, entry_text in extract_bib_entries(content):
            state.keys.add(key)
            doi = extract_simple_bib_field(entry_text, "doi")
            pmid = extract_simple_bib_field(entry_text, "pmid")
            pmcid = extract_simple_bib_field(entry_text, "pmcid")
            if doi:
                state.dois.add(doi.lower())
            if pmid:
                state.pmids.add(pmid)
                state.pmid_to_key[pmid] = key
            if pmcid:
                state.pmcids.add(pmcid.upper())
    return state


def ascii_tokens(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    return [token for token in NON_ALNUM_PATTERN.sub(" ", ascii_text.lower()).split() if token]


def bibtex_escape(value: str) -> str:
    escaped = value.replace("\\", r"\\")
    escaped = escaped.replace("{", r"\{").replace("}", r"\}")
    escaped = escaped.replace("%", r"\%").replace("&", r"\&").replace("_", r"\_")
    return escaped.strip()


# custom-plainnat.bst renders doi and url verbatim through \Url, which takes an underscore
# literally. Escaping it there puts a backslash on the printed page (Springer's 10.1007/82_2020_212).
VERBATIM_FIELDS = {"doi", "url"}


def bibtex_escape_field(name: str, value: str) -> str:
    """Escape a field value, leaving the underscore alone in verbatim-rendered fields."""
    escaped = bibtex_escape(value)
    if name in VERBATIM_FIELDS:
        escaped = escaped.replace(r"\_", "_")
    return escaped


def build_citation_key(record: ArticleRecord, existing_keys: set[str]) -> str:
    author_part = "".join(token.capitalize() for token in ascii_tokens(record.lead_author_surname or "Unknown")) or "Unknown"
    year_part = record.year or "nd"
    title_tokens = [token for token in ascii_tokens(record.title) if token not in TITLE_STOPWORDS][:4]
    slug = "-".join(title_tokens) or f"pmid-{record.pmid}"
    base_key = f"{author_part}{year_part}-{slug}"
    if base_key not in existing_keys:
        return base_key

    fallback_key = f"{base_key}-pmid{record.pmid}"
    if fallback_key not in existing_keys:
        return fallback_key

    suffix = 2
    while f"{fallback_key}-{suffix}" in existing_keys:
        suffix += 1
    return f"{fallback_key}-{suffix}"


def record_exists_in_bib(record: ArticleRecord, bib_state: BibState) -> bool:
    return (
        (record.doi is not None and record.doi.lower() in bib_state.dois)
        or record.pmid in bib_state.pmids
        or (record.pmcid is not None and record.pmcid.upper() in bib_state.pmcids)
    )


def render_bibtex_entry(record: ArticleRecord, citation_key: str) -> str:
    fields: list[tuple[str, str | None]] = [
        ("title", record.title),
        ("journal", record.journal),
        ("year", record.year),
        ("volume", record.volume),
        ("number", record.number),
        ("pages", record.pages),
        ("publisher", record.publisher),
        ("doi", record.doi),
        ("pmid", record.pmid),
        ("pmcid", record.pmcid),
        ("url", f"https://pubmed.ncbi.nlm.nih.gov/{record.pmid}/"),
    ]

    rendered_fields = [
        f"  {name} = {{{bibtex_escape_field(name, value)}}},"
        for name, value in fields
        if value
    ]
    if record.bib_authors:
        rendered_fields.insert(1, f"  author = {{{' and '.join(record.bib_authors)}}},")
    return "\n".join([f"@article{{{citation_key},", *rendered_fields, "}"])


def fetch_crossref_publisher(
    session: requests.Session,
    doi: str,
    *,
    email: str | None,
    timeout: float,
) -> str | None:
    params: dict[str, str] = {}
    if email:
        params["mailto"] = email
    try:
        response = get_with_retry(
            session,
            f"{CROSSREF_WORKS_URL}/{doi}",
            params=params,
            timeout=timeout,
            attempts=2,
        )
        return response.json().get("message", {}).get("publisher") or None
    except (requests.RequestException, ValueError):
        return None


def patch_missing_bib_fields(entry_text: str, record: ArticleRecord) -> tuple[str, list[str]]:
    """Add fields present in record but absent in entry_text. Returns (updated_text, added_field_names)."""
    candidates: list[tuple[str, str | None]] = [
        ("volume", record.volume),
        ("number", record.number),
        ("pages", record.pages),
        ("publisher", record.publisher),
        ("journal", record.journal),
        ("year", record.year),
        ("doi", record.doi),
        ("pmcid", record.pmcid),
    ]

    new_lines: list[str] = []
    added: list[str] = []
    for field_name, value in candidates:
        if not value:
            continue
        if extract_simple_bib_field(entry_text, field_name):
            continue
        new_lines.append(f"  {field_name} = {{{bibtex_escape_field(field_name, value)}}},")
        added.append(field_name)

    if not new_lines:
        return entry_text, []

    rstripped = entry_text.rstrip()
    close_pos = rstripped.rfind("}")
    if close_pos == -1:
        return entry_text, []

    insertion = "\n".join(new_lines) + "\n"
    updated = rstripped[:close_pos] + insertion + "}" + entry_text[len(rstripped):]
    return updated, added


def reeval_manuscripts_bib(
    session: requests.Session,
    *,
    email: str | None,
    timeout: float,
) -> int:
    """Re-fetch PubMed metadata for every PMID in manuscripts.bib and fill in missing fields.

    Also queries Crossref for publisher when a DOI is available. Returns the number of
    entries patched.
    """
    if not MANUSCRIPT_BIB_PATH.exists():
        LOGGER.warning("manuscripts.bib not found; nothing to re-evaluate.")
        return 0

    content = MANUSCRIPT_BIB_PATH.read_text(encoding="utf-8", errors="replace")
    entries = extract_bib_entries(content)
    pmid_entries = [(key, text) for key, text in entries if extract_simple_bib_field(text, "pmid")]

    if not pmid_entries:
        LOGGER.info("No entries with PMID found in manuscripts.bib.")
        return 0

    LOGGER.info(
        "Re-evaluating %d entries in %s",
        len(pmid_entries),
        MANUSCRIPT_BIB_PATH.relative_to(REPO_ROOT),
    )
    patched = 0

    for key, entry_text in pmid_entries:
        pmid = extract_simple_bib_field(entry_text, "pmid")
        assert pmid

        try:
            records = fetch_pubmed_records(session, [pmid], email=email, timeout=timeout)
        except (requests.RequestException, ET.ParseError) as exc:
            LOGGER.warning("PubMed fetch failed for %s (PMID %s): %s", key, pmid, exc)
            continue

        if not records:
            LOGGER.warning("PMID %s (%s) not found in PubMed", pmid, key)
            continue

        record = records[0]

        # Fetch publisher via Crossref only when DOI is present and publisher is absent.
        doi_for_crossref = record.doi or extract_simple_bib_field(entry_text, "doi")
        if doi_for_crossref and not extract_simple_bib_field(entry_text, "publisher"):
            record.publisher = fetch_crossref_publisher(session, doi_for_crossref, email=email, timeout=timeout)

        updated_text, added_fields = patch_missing_bib_fields(entry_text, record)

        if added_fields:
            content = content.replace(entry_text, updated_text, 1)
            LOGGER.info("Patched %s: added %s", key, ", ".join(added_fields))
            patched += 1
        else:
            LOGGER.debug("Entry %s already complete", key)

    if patched:
        MANUSCRIPT_BIB_PATH.write_text(content, encoding="utf-8")
        LOGGER.info(
            "Updated %d/%d entries in %s",
            patched,
            len(pmid_entries),
            MANUSCRIPT_BIB_PATH.relative_to(REPO_ROOT),
        )
    else:
        LOGGER.info("All %d entries already complete; no changes made.", len(pmid_entries))

    return patched


def append_manuscript_bib_entry(record: ArticleRecord, bib_state: BibState) -> str | None:
    """Add a BibTeX entry for *record* to manuscripts.bib.  Returns the citation key on success,
    or None if the entry already existed."""
    if record_exists_in_bib(record, bib_state):
        LOGGER.info("Bibliography already contains PMID %s; skipping BibTeX append.", record.pmid)
        return None

    citation_key = build_citation_key(record, bib_state.keys)
    entry = render_bibtex_entry(record, citation_key)
    MANUSCRIPT_BIB_PATH.parent.mkdir(parents=True, exist_ok=True)

    if MANUSCRIPT_BIB_PATH.exists():
        existing_content = MANUSCRIPT_BIB_PATH.read_text(encoding="utf-8", errors="replace").rstrip()
    else:
        existing_content = MANUSCRIPT_BIB_HEADER

    new_content = f"{existing_content}\n\n{entry}\n"
    MANUSCRIPT_BIB_PATH.write_text(new_content, encoding="utf-8")

    bib_state.keys.add(citation_key)
    bib_state.pmids.add(record.pmid)
    bib_state.pmid_to_key[record.pmid] = citation_key
    if record.doi:
        bib_state.dois.add(record.doi.lower())
    if record.pmcid:
        bib_state.pmcids.add(record.pmcid.upper())

    LOGGER.info("Added BibTeX entry %s to %s", citation_key, MANUSCRIPT_BIB_PATH.relative_to(REPO_ROOT))
    return citation_key


def cache_processed_pdf_name(pdf_name: str, bib_state: BibState) -> bool:
    normalized_pdf_name = normalize_filename_key(pdf_name)
    if normalized_pdf_name in bib_state.cached_pdf_names:
        return False

    MANUSCRIPT_BIB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if MANUSCRIPT_BIB_PATH.exists():
        existing_content = MANUSCRIPT_BIB_PATH.read_text(encoding="utf-8", errors="replace").rstrip()
    else:
        existing_content = MANUSCRIPT_BIB_HEADER

    if existing_content:
        new_content = f"{existing_content}\n{CACHED_PDF_COMMENT_PREFIX}{pdf_name}\n"
    else:
        new_content = f"{CACHED_PDF_COMMENT_PREFIX}{pdf_name}\n"
    MANUSCRIPT_BIB_PATH.write_text(new_content, encoding="utf-8")

    bib_state.cached_pdf_names.add(normalized_pdf_name)
    LOGGER.info("Recorded processed PDF filename %s in %s", pdf_name, MANUSCRIPT_BIB_PATH.relative_to(REPO_ROOT))
    return True


def backfill_processed_output_cache(output_dir: Path, bib_state: BibState) -> int:
    backfilled = 0
    for pdf_path in sorted(output_dir.glob("*.pdf")):
        md_path = output_dir / f"{pdf_path.stem}.md"
        if not md_path.exists():
            continue
        if cache_processed_pdf_name(pdf_path.name, bib_state):
            backfilled += 1
    return backfilled


def refresh_allpapers() -> str:
    """Run combine-references.py and return its captured output.  Raises RuntimeError on failure."""
    command = [sys.executable, str(COMBINE_REFERENCES_SCRIPT)]
    result = subprocess.run(
        command,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    output = (result.stdout + result.stderr).strip()
    if result.returncode != 0:
        message = output or "Unknown error"
        raise RuntimeError(f"Failed to regenerate allpapers.bib: {message}")

    LOGGER.debug("combine-references output:\n%s", output)
    return output


def render_markdown(
    *,
    title: str,
    source_mode: str,
    original_query: str,
    pdf_source: str,
    extracted_text: str,
    record: ArticleRecord | None,
    parsed_pdf_title: str | None = None,
    pubmed_title_query: str | None = None,
) -> str:
    lines = [
        f"# {title}",
        "",
        "## Metadata",
        "",
        f"- Query mode: {source_mode}",
        f"- Original query: {original_query}",
        f"- Matched PubMed record: {'yes' if record else 'no'}",
    ]

    if parsed_pdf_title:
        lines.append(f"- Parsed PDF title: {parsed_pdf_title}")
    if pubmed_title_query:
        lines.append(f"- PubMed title query: {pubmed_title_query}")

    lines.extend(
        [
            f"- PMID: {record.pmid if record else 'N/A'}",
            f"- PMCID: {record.pmcid if record and record.pmcid else 'N/A'}",
            f"- DOI: {record.doi if record and record.doi else 'N/A'}",
            f"- Journal: {record.journal if record and record.journal else 'N/A'}",
            f"- Year: {record.year if record and record.year else 'N/A'}",
            f"- Authors: {', '.join(record.authors) if record and record.authors else 'N/A'}",
            f"- PDF source: {pdf_source}",
        ]
    )

    if record and record.abstract:
        lines.extend(["", "## Abstract", "", record.abstract])

    lines.extend(["", "## Extracted Full Text", ""])
    if extracted_text:
        lines.append(extracted_text)
    else:
        lines.append("_No machine-readable text could be extracted from this PDF._")
    lines.append("")
    return "\n".join(lines)


def resolve_article_from_pdf(
    session: requests.Session,
    title_candidates: list[str],
    *,
    email: str | None,
    timeout: float,
) -> tuple[ArticleRecord | None, str | None]:
    for candidate in title_candidates[:5]:
        try:
            record = resolve_article(
                session,
                candidate,
                mode="title",
                email=email,
                timeout=timeout,
            )
        except (requests.RequestException, ET.ParseError) as exc:
            LOGGER.error("PubMed lookup failed while processing a local PDF: %s", exc)
            return None, None
        if record is not None:
            return record, candidate
    return None, None


def write_local_pdf(source_pdf_path: Path, output_pdf_path: Path) -> None:
    if source_pdf_path.resolve() == output_pdf_path.resolve():
        return
    shutil.copyfile(source_pdf_path, output_pdf_path)


def process_remote_query(
    item: InputItem,
    *,
    session: requests.Session,
    output_dir: Path,
    email: str | None,
    timeout: float,
    bib_state: BibState,
) -> ProcessResult:
    query = item.raw_value.strip()

    try:
        record = resolve_article(
            session,
            query,
            mode=item.mode,
            email=email,
            timeout=timeout,
        )
    except (requests.RequestException, ET.ParseError) as exc:
        LOGGER.error("PubMed lookup failed for '%s': %s", query, exc)
        return ProcessResult(success=False)

    if record is None:
        warnings.warn(f"No PubMed record matched '{query}'.", stacklevel=1)
        return ProcessResult(success=False)

    LOGGER.info("Resolved PMID %s: %s", record.pmid, record.title)

    # Add bib entry now — before we even try to get the PDF.
    citation_key = append_manuscript_bib_entry(record, bib_state)
    bib_added = citation_key is not None
    if not bib_added:
        citation_key = bib_state.pmid_to_key.get(record.pmid)

    def _citation_only_result(reason: str) -> ProcessResult:
        # A free-to-read article outside PMC's open-access dataset can only be downloaded by a person in a browser.
        if record.pmcid:
            manual_url = f"https://pmc.ncbi.nlm.nih.gov/articles/{record.pmcid}/"
        elif record.doi:
            manual_url = f"https://doi.org/{record.doi}"
        else:
            manual_url = f"https://pubmed.ncbi.nlm.nih.gov/{record.pmid}/"
        console.print(
            f"[yellow]⚠  PDF unavailable for PMID {record.pmid}[/yellow] — "
            f"[dim]{reason}[/dim]\n"
            f"   Citation [cyan]{citation_key or '(already in library)'}[/cyan] added to library.\n"
            f"   Download it in a browser from {manual_url} and run: "
            f"[cyan]python scripts/fetch_pubmed_pdf.py <saved>.pdf[/cyan]"
        )
        return ProcessResult(success=True, bib_added=bib_added, pdf_downloaded=False, citation_key=citation_key)

    try:
        candidate_urls = discover_pdf_urls(session, record, timeout=timeout)
    except requests.RequestException as exc:
        return _citation_only_result(f"PDF discovery failed: {exc}")

    if not candidate_urls:
        return _citation_only_result("no accessible PDF URL found")

    output_stem = build_output_stem(record)
    pdf_path = output_dir / f"{output_stem}.pdf"
    md_path = output_dir / f"{output_stem}.md"
    pdf_source = download_pdf(session, candidate_urls, pdf_path, timeout=timeout)
    if pdf_source is None:
        return _citation_only_result("candidate URLs did not return a PDF")

    LOGGER.info("Saved PDF to %s", pdf_path.relative_to(REPO_ROOT))

    try:
        extracted_text, _, _ = extract_pdf_text_and_title_candidates(pdf_path)
    except Exception as exc:  # noqa: BLE001
        warnings.warn(
            f"PDF downloaded but text extraction failed for {pdf_path.name}: {exc}",
            stacklevel=1,
        )
        extracted_text = ""

    md_path.write_text(
        render_markdown(
            title=record.title,
            source_mode=item.mode,
            original_query=query,
            pdf_source=pdf_source,
            extracted_text=extracted_text,
            record=record,
        ),
        encoding="utf-8",
    )
    LOGGER.info("Saved extracted text to %s", md_path.relative_to(REPO_ROOT))
    if not extracted_text:
        warnings.warn(
            f"The PDF was saved, but no machine-readable text was extracted from {pdf_path.name}.",
            stacklevel=1,
        )

    cache_processed_pdf_name(pdf_path.name, bib_state)
    return ProcessResult(success=True, bib_added=bib_added, pdf_downloaded=True, citation_key=citation_key)


def process_local_pdf(
    item: InputItem,
    *,
    session: requests.Session,
    output_dir: Path,
    email: str | None,
    timeout: float,
    bib_state: BibState,
) -> ProcessResult:
    if item.path is None or not item.path.exists() or not item.path.is_file():
        warnings.warn(f"PDF input not found: {item.raw_value}", stacklevel=1)
        return ProcessResult(success=False)
    if item.path.suffix.lower() != ".pdf":
        warnings.warn(f"Input is not a PDF file: {item.path}", stacklevel=1)
        return ProcessResult(success=False)

    output_pdf_path = output_dir / item.path.name
    md_path = output_dir / f"{item.path.stem}.md"
    if normalize_filename_key(item.path.name) in bib_state.cached_pdf_names and md_path.exists():
        LOGGER.debug(
            "Skipping local PDF '%s': already indexed in %s",
            item.path.name,
            MANUSCRIPT_BIB_PATH.relative_to(REPO_ROOT),
        )
        return ProcessResult(success=True)

    try:
        extracted_text, title_candidates, metadata_title = extract_pdf_text_and_title_candidates(item.path)
    except Exception as exc:  # noqa: BLE001
        warnings.warn(f"Could not read PDF '{item.path}': {exc}", stacklevel=1)
        return ProcessResult(success=False)

    parsed_pdf_title = title_candidates[0] if title_candidates else metadata_title or item.path.stem
    record, matched_title_query = resolve_article_from_pdf(
        session,
        title_candidates,
        email=email,
        timeout=timeout,
    )
    if record is None:
        warnings.warn(
            f"No PubMed record matched the parsed title for PDF '{item.path.name}'.",
            stacklevel=1,
        )
    else:
        LOGGER.info("Resolved local PDF '%s' to PMID %s", item.path.name, record.pmid)

    write_local_pdf(item.path, output_pdf_path)
    LOGGER.info("Saved PDF to %s", output_pdf_path.relative_to(REPO_ROOT))

    md_path.write_text(
        render_markdown(
            title=record.title if record else parsed_pdf_title,
            source_mode="pdf",
            original_query=str(item.path),
            pdf_source=str(item.path),
            extracted_text=extracted_text,
            record=record,
            parsed_pdf_title=parsed_pdf_title,
            pubmed_title_query=matched_title_query,
        ),
        encoding="utf-8",
    )
    LOGGER.info("Saved extracted text to %s", md_path.relative_to(REPO_ROOT))
    if not extracted_text:
        warnings.warn(
            f"No machine-readable text was extracted from {output_pdf_path.name}.",
            stacklevel=1,
        )

    new_key = append_manuscript_bib_entry(record, bib_state) if record else None
    # Only mark as cached when we have bibliographic coverage (record found, either
    # newly added or already present). A failed PubMed lookup leaves the PDF uncached
    # so the next run retries the lookup.
    if record is not None:
        cache_processed_pdf_name(output_pdf_path.name, bib_state)
    citation_key = new_key or (bib_state.pmid_to_key.get(record.pmid) if record else None)
    return ProcessResult(success=True, bib_added=new_key is not None, citation_key=citation_key, pdf_downloaded=True)


def process_item(
    item: InputItem,
    *,
    session: requests.Session,
    output_dir: Path,
    email: str | None,
    timeout: float,
    bib_state: BibState,
) -> ProcessResult:
    label = item.source_label or item.raw_value
    LOGGER.debug("Processing %s", label)

    if item.mode == "pdf":
        return process_local_pdf(
            item,
            session=session,
            output_dir=output_dir,
            email=email,
            timeout=timeout,
            bib_state=bib_state,
        )

    return process_remote_query(
        item,
        session=session,
        output_dir=output_dir,
        email=email,
        timeout=timeout,
        bib_state=bib_state,
    )


if __name__ == "__main__":
    main()