"""Shared helpers for the EuroRenovate pipeline.

Standard library plus PyYAML only. Nothing in here calls a language model:
everything in tools/ is deterministic so that it can act as a check on the
parts of the pipeline that are not.
"""
from __future__ import annotations

import gzip
import hashlib
import re
import shutil
import subprocess
import time
import unicodedata
import urllib.error
import urllib.request
import zlib
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
ENTRIES = DATA / "entries"
SNAPSHOTS = DATA / "snapshots"
REVIEWED = SNAPSHOTS / "reviewed"

USER_AGENT = (
    "EuroRenovateWatcher/0.1 (+https://eurorenovate.com/about/; "
    "daily change monitoring of official sources)"
)
MAX_BYTES = 8 * 1024 * 1024
THIN_CHARS = 400  # less extracted text than this usually means JS-rendered or blocked

COUNTRIES = {
    "EU": "European Union",
    "AT": "Austria", "BE": "Belgium", "BG": "Bulgaria", "HR": "Croatia",
    "CY": "Cyprus", "CZ": "Czechia", "DK": "Denmark", "EE": "Estonia",
    "FI": "Finland", "FR": "France", "DE": "Germany", "GR": "Greece",
    "HU": "Hungary", "IE": "Ireland", "IT": "Italy", "LV": "Latvia",
    "LT": "Lithuania", "LU": "Luxembourg", "MT": "Malta", "NL": "Netherlands",
    "PL": "Poland", "PT": "Portugal", "RO": "Romania", "SK": "Slovakia",
    "SI": "Slovenia", "ES": "Spain", "SE": "Sweden",
}

ENTRY_TYPES = {
    "law-adopted": "Law adopted or published",
    "law-in-force": "Entry into force",
    "draft": "Draft or bill",
    "consultation": "Consultation",
    "notification": "Notification to the Commission",
    "infringement": "Infringement step",
    "plan": "National building renovation plan",
    "guidance": "Official guidance",
    "other": "Other",
}


def load_yaml(path: Path):
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def host_of(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def host_allowed(host: str, allowed: list[str]) -> bool:
    """True if host equals an allowed domain or is a subdomain of one."""
    host = host.lower().rstrip(".")
    return any(host == d or host.endswith("." + d) for d in allowed)


# --------------------------------------------------------------------------
# Text extraction
# --------------------------------------------------------------------------

_SKIP = {"script", "style", "noscript", "template", "svg", "head"}
_BLOCK = {
    "p", "div", "li", "ul", "ol", "tr", "table", "section", "article", "main",
    "h1", "h2", "h3", "h4", "h5", "h6", "br", "dt", "dd", "blockquote",
    "header", "footer", "nav", "aside", "figure", "figcaption", "td", "th",
    "form", "option", "hr", "pre", "address",
}


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag == "body":
            # </head> is optional in HTML; whatever was open, the body starts here.
            self._skip_depth = 0
        elif tag in _SKIP:
            self._skip_depth += 1
        elif tag in _BLOCK:
            self.parts.append("\n")

    def handle_startendtag(self, tag, attrs):
        if tag in _BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in _SKIP:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag in _BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip_depth:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    """Visible text of an HTML page, one block per line, whitespace collapsed."""
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    lines = []
    for raw in "".join(parser.parts).splitlines():
        line = re.sub(r"\s+", " ", raw.replace(" ", " ")).strip()
        if line:
            lines.append(line)
    return "\n".join(lines) + ("\n" if lines else "")


_PUNCT = str.maketrans({
    "‘": "'", "’": "'", "‚": "'", "‛": "'",
    "“": '"', "”": '"', "„": '"', "«": '"', "»": '"',
    "‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-",
    "­": "",  # soft hyphen
    " ": " ", " ": " ", " ": " ",
})


def normalize_for_match(text: str) -> str:
    """Normalisation used to compare a quote with a source text.

    Typographic variants of quotes, dashes and spaces are unified and runs of
    whitespace collapsed. Letters, digits and word order are left untouched,
    so a paraphrase never matches.
    """
    text = unicodedata.normalize("NFKC", text).translate(_PUNCT)
    return re.sub(r"\s+", " ", text).strip()


def quote_in_text(quote: str, text: str) -> bool:
    return normalize_for_match(quote) in normalize_for_match(text)


def word_count(text: str) -> int:
    return len(text.split())


# --------------------------------------------------------------------------
# Fetching
# --------------------------------------------------------------------------

class FetchError(Exception):
    pass


@dataclass
class Fetched:
    url: str
    status: int
    content_type: str
    text: str
    raw_bytes: int = 0


def _decode(body: bytes, content_type: str) -> str:
    match = re.search(r"charset=([\w-]+)", content_type, re.I)
    candidates = [match.group(1)] if match else []
    meta = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", body[:4096], re.I)
    if meta:
        candidates.append(meta.group(1).decode("ascii", "replace"))
    for enc in candidates + ["utf-8"]:
        try:
            return body.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return body.decode("utf-8", errors="replace")


def _pdf_to_text(body: bytes) -> str:
    if not shutil.which("pdftotext"):
        raise FetchError("source is a PDF and pdftotext is not installed")
    proc = subprocess.run(
        ["pdftotext", "-enc", "UTF-8", "-", "-"],
        input=body, capture_output=True, timeout=120, check=False,
    )
    if proc.returncode != 0:
        raise FetchError(f"pdftotext failed: {proc.stderr.decode('utf-8', 'replace')[:200]}")
    lines = [re.sub(r"\s+", " ", l).strip() for l in proc.stdout.decode("utf-8", "replace").splitlines()]
    return "\n".join(l for l in lines if l) + "\n"


def _inflate(body: bytes, encoding: str) -> bytes:
    """Undo a Content-Encoding the server applied without being asked."""
    encoding = encoding.lower().strip()
    try:
        if encoding in ("gzip", "x-gzip") or body[:2] == b"\x1f\x8b":
            return gzip.decompress(body)
        if encoding == "deflate":
            try:
                return zlib.decompress(body)
            except zlib.error:
                return zlib.decompress(body, -zlib.MAX_WBITS)
    except (OSError, EOFError, zlib.error) as exc:
        raise FetchError(f"could not decode {encoding or 'gzip'} body: {exc}") from exc
    if encoding and encoding != "identity":
        raise FetchError(f"unsupported Content-Encoding: {encoding}")
    return body


def _request(url: str, timeout: int):
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/pdf;q=0.9,*/*;q=0.5",
        "Accept-Language": "en,de;q=0.8,fr;q=0.7,nl;q=0.7",
        "Accept-Encoding": "gzip, identity",
    })
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return (response.status, response.headers.get("Content-Type", ""),
                response.headers.get("Content-Encoding", ""), response.read(MAX_BYTES + 1))


def fetch(url: str, timeout: int = 40, allow_http: bool = False, retries: int = 1) -> Fetched:
    """Fetch a URL and return its visible text. Raises FetchError on any failure.

    A network-level failure (reset, TLS error, timeout) is retried once after a
    short pause; an HTTP error status is not.
    """
    scheme = urlparse(url).scheme
    if scheme != "https" and not (allow_http and scheme == "http"):
        raise FetchError(f"refusing non-https URL: {url}")
    attempt = 0
    while True:
        try:
            status, content_type, encoding, body = _request(url, timeout)
            break
        except urllib.error.HTTPError as exc:
            exc.close()
            raise FetchError(f"HTTP {exc.code}") from exc
        except Exception as exc:  # URLError, timeouts, TLS, connection resets
            if attempt >= retries:
                raise FetchError(f"{type(exc).__name__}: {exc}") from exc
            attempt += 1
            time.sleep(3)
    if len(body) > MAX_BYTES:
        raise FetchError(f"response larger than {MAX_BYTES} bytes")
    raw_bytes = len(body)
    body = _inflate(body, encoding)
    if "pdf" in content_type.lower() or body[:5] == b"%PDF-":
        text = _pdf_to_text(body)
    else:
        text = html_to_text(_decode(body, content_type))
    return Fetched(url=url, status=status, content_type=content_type, text=text, raw_bytes=raw_bytes)
