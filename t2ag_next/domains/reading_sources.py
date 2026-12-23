"""Reading-source identities and coordinates, independent of learning progress.

Legacy strings and resources without a role remain opaque. Source inspection
never follows a stored locator; only ``verify_file`` reads an explicit local
path. All returned source objects are copies, with no progress fields merged.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import os
from pathlib import Path
import re

from t2ag_next.core.model import DomainError, require


MEDIA = frozenset({"pdf", "paper", "wechat", "epub", "mobi", "text", "screen"})
_BASE = {"identity", "role", "title", "locator"}
_DOCUMENT = _BASE | {"book_id", "medium", "sha256", "page_count"}
_BOOK = _BASE | {"edition", "medium", "documents"}
_REFERENCE = _BASE | {"book_id", "edition", "medium", "sha256", "page_count"}
_MATERIAL = _BASE | {"book_id", "document_id", "kind", "body", "basis", "source_sha256",
                     "range", "replaces", "original_sections", "rationale", "conflicts"}
_ROLES = {"book": _BOOK, "document": _DOCUMENT, "reference": _REFERENCE, "material": _MATERIAL}
_IDENTITY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/@+\-]{0,127}\Z")
_SHA = re.compile(r"[0-9a-f]{64}\Z")
# Encoded positions may include EPUB CFI delimiters; prose and titles are not
# neutral coordinates. Chinese numeric labels cover common paper/WeChat use.
_COORDINATE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/#@+(),!\[\]^%=\-]{0,159}\Z")
_CHINESE_NUMBER = re.compile(r"第?[零〇一二三四五六七八九十百千万两0-9]+[章节卷篇部页段]?\Z")
_LOCATION = {"page", "printed_page", "chapter", "section", "paragraph", "position", "edge"}
_EDGES = {"before_heading", "after_heading", "before", "after", "start", "end"}


def _identity(value):
    require(isinstance(value, str) and _IDENTITY.fullmatch(value), "READING_RESOURCE",
            "Use a short stable source identity, not source prose or a title.")


def _text(item, name):
    require(isinstance(item.get(name), str) and bool(item[name].strip()), "READING_RESOURCE",
            "Structured sources need their actual identity, title, edition and locator.")


def _source_metadata(item):
    if "medium" in item:
        require(isinstance(item["medium"], str) and item["medium"] in MEDIA,
                "READING_MEDIUM", "Use a supported reading medium.")
    if "sha256" in item:
        require(isinstance(item["sha256"], str) and _SHA.fullmatch(item["sha256"]),
                "READING_SOURCE", "Source fingerprints are lowercase SHA-256 digests.")
    if "page_count" in item:
        require(type(item["page_count"]) is int and item["page_count"] > 0,
                "READING_SOURCE", "A known physical page count must be a positive integer.")


def _validate_resource(item, *, nested=False):
    require(isinstance(item, (str, dict)), "READING_RESOURCES", "Resources must be strings or objects.")
    if isinstance(item, str) or "role" not in item and not nested:
        return  # Historical resource shapes have no implied book/document role.
    role = item.get("role", "document")
    require(isinstance(role, str) and role in _ROLES, "READING_RESOURCE_ROLE",
            "Use book, document, reference or material for structured resources.")
    require(not nested or role == "document", "READING_RESOURCE_ROLE", "Only documents belong inside a book.")
    allowed = _DOCUMENT - {"book_id"} if nested else _ROLES[role]
    require(set(item) <= allowed, "READING_RESOURCE_FIELD", "Unsupported structured source fields.")
    for name in ("identity", "title", "locator"):
        _text(item, name)
    _identity(item["identity"])
    _source_metadata(item)
    if role in {"book", "reference"}:
        _text(item, "edition")
        require("medium" in item, "READING_MEDIUM", "Each book edition needs its own medium.")
    if role in {"document", "reference", "material"} and not nested:
        _identity(item.get("book_id"))
    if role == "material":
        _identity(item.get("document_id"))
    if role == "book" and "documents" in item:
        require(isinstance(item["documents"], list), "READING_RESOURCES", "Book documents must be a list.")
        for doc in item["documents"]:
            require(isinstance(doc, dict), "READING_RESOURCES", "Book documents must be structured objects.")
            _validate_resource(doc, nested=True)


def _resources(reading):
    resources = reading.get("resources", [])
    require(isinstance(resources, list), "READING_RESOURCES", "Reading resources must be a list.")
    return resources


def _readable_source(item, *, nested=False):
    """Recognize complete source records without upgrading opaque old facts.

    Old rules allowed arbitrary role dictionaries. A role alone therefore does
    not establish the new source contract. Malformed children are omitted, not
    repaired or merged into a valid sibling. Writes still use the strict helper.
    """
    if not isinstance(item, dict):
        return None
    source = deepcopy(item)
    if source.get("role") == "book":
        children = source.pop("documents", [])
        if not isinstance(children, list):
            return None
    else:
        children = None
    try:
        _validate_resource(source, nested=nested)
    except DomainError:
        return None
    if not nested and source.get("role") not in ("book", "document", "reference", "material"):
        return None
    if children is not None:
        valid = [_readable_source(child, nested=True) for child in children]
        # Keep duplicate identities until documents() sees embedded and flat
        # sources together; none of the ambiguous occurrences may win.
        source["documents"] = [child for child in valid if child is not None]
    return source


def _unambiguous(items):
    """Exclude every occurrence of a repeated identity instead of choosing one."""
    result, duplicates = {}, set()
    for item in items:
        if item is None:
            continue
        identity = item["identity"]
        if identity in result:
            duplicates.add(identity)
        result[identity] = item
    return {identity: item for identity, item in result.items() if identity not in duplicates}


def books(reading):
    """Return complete main-book sources; incomplete historical roles stay opaque."""
    return _unambiguous(_readable_source(item) for item in _resources(reading)
                        if isinstance(item, dict) and item.get("role") == "book")


def documents(reading, book_id):
    """Index embedded and appended documents; inherit only the book's medium."""
    registered = books(reading)
    require(isinstance(book_id, str) and book_id in registered, "READING_BOOK", "The book is not registered in this reading.")
    book = registered[book_id]
    embedded = book.get("documents", [])
    appended = [_readable_source(r) for r in _resources(reading) if isinstance(r, dict)
                and r.get("role") == "document" and r.get("book_id") == book_id]
    result = _unambiguous([*embedded, *appended])
    for doc in result.values():
        if "medium" not in doc and "medium" in book:
            doc["medium"] = book["medium"]
    return result


def resolve(reading, book_id, document_id=None):
    """Resolve within this AR; no title matching or reference substitution."""
    registered = books(reading)
    require(isinstance(book_id, str) and book_id in registered, "READING_BOOK", "The book is not registered in this reading.")
    book = registered[book_id]
    if document_id is None:
        return book, None
    registered_docs = documents(reading, book_id)
    require(isinstance(document_id, str) and document_id in registered_docs, "READING_DOCUMENT",
            "The document is not registered under this book.")
    return book, registered_docs[document_id]


def resolve_selected(reading, book_id, document_id):
    """Resolve explicit identities without loading another book or volume.

    The returned book has the same header as ``resolve`` and contains only the
    selected embedded document (or none for an appended document). A ``None``
    document selects just the book header, never all of its documents. Titles
    and editions are not selectors; legacy invalid members remain opaque and
    repeated valid identities remain ambiguous, as in the whole-book entry.
    """
    require(isinstance(book_id, str), "READING_BOOK", "The book is not registered in this reading.")
    resources = _resources(reading)
    selected_books = []
    for item in resources:
        if not (isinstance(item, dict) and item.get("role") == "book"
                and item.get("identity") == book_id):
            continue
        # Exclude children before copying or validating the selected book's
        # header. Only neutral identities of the children may be scanned later.
        if not (set(item) - {"documents"} <= _BOOK - {"documents"}):
            continue
        children = item.get("documents", [])
        if not isinstance(children, list):
            continue
        header = {name: item[name] for name in item if name != "documents"}
        try:
            _validate_resource(header)
        except DomainError:
            continue
        selected_books.append((header, children))
    require(len(selected_books) == 1, "READING_BOOK", "The book is not registered in this reading.")
    header, children = selected_books[0]
    if document_id is None:
        return {**deepcopy(header), "documents": []}, None
    require(isinstance(document_id, str), "READING_DOCUMENT",
            "The document is not registered under this book.")
    selected_docs = []
    for nested, members in ((True, children), (False, resources)):
        for item in members:
            if not isinstance(item, dict) or item.get("identity") != document_id:
                continue
            if not nested and (item.get("role") != "document" or item.get("book_id") != book_id):
                continue
            try:
                _validate_resource(item, nested=nested)
            except DomainError:
                continue
            selected_docs.append((nested, item))
    require(len(selected_docs) == 1, "READING_DOCUMENT",
            "The document is not registered under this book.")
    nested, item = selected_docs[0]
    book = {**deepcopy(header), "documents": [deepcopy(item)] if nested else []}
    document = deepcopy(item)
    if "medium" not in document:
        document["medium"] = book["medium"]
    return book, document


def validate_resources(existing, additions):
    """Validate an append/create without modifying either list.

    Existing opaque resources are retained. New structured resources may refer
    to a book registered in the same request, irrespective of list ordering.
    Per-book document identities include both embedded and appended documents.
    The journal, not this validator, owns request replay/idempotency.
    """
    require(isinstance(existing, list) and isinstance(additions, list), "READING_RESOURCES", "Reading resources must be lists.")
    used = {r["identity"] for r in existing if isinstance(r, dict) and isinstance(r.get("identity"), str)}
    for item in additions:
        _validate_resource(item)
        if isinstance(item, dict) and "identity" in item:
            identity = item["identity"]
            require(isinstance(identity, str), "READING_RESOURCE", "Resource identity must be a string.")
            require(identity not in used, "RESOURCE_EXISTS", "An existing resource identity is not replaced.")
            used.add(identity)
    combined = {"resources": [*existing, *additions]}
    registered = books(combined)
    # Reserve existing document identities even when their old shape cannot be
    # projected. New requests cannot replace or silently reinterpret old facts.
    doc_ids = set()
    for item in existing:
        if not isinstance(item, dict):
            continue
        if item.get("role") == "document" and isinstance(item.get("book_id"), str) and isinstance(item.get("identity"), str):
            doc_ids.add((item["book_id"], item["identity"]))
        if item.get("role") == "book" and isinstance(item.get("identity"), str) and isinstance(item.get("documents"), list):
            doc_ids.update((item["identity"], doc["identity"]) for doc in item["documents"]
                           if isinstance(doc, dict) and isinstance(doc.get("identity"), str))
    for item in additions:
        if not isinstance(item, dict):
            continue
        pairs = []
        if item.get("role") == "book":
            pairs = [(item["identity"], doc["identity"]) for doc in item.get("documents", [])]
        elif item.get("role") == "document":
            pairs = [(item["book_id"], item["identity"])]
        for pair in pairs:
            require(pair not in doc_ids, "READING_DOCUMENT_EXISTS", "A document is already registered under this book.")
            doc_ids.add(pair)
    for item in additions:
        if not isinstance(item, dict) or item.get("role") not in {"reference", "document", "material"}:
            continue
        require(item["book_id"] in registered, "READING_BOOK", "The source must belong to a registered main book.")
        if item["role"] == "material":
            resolve(combined, item["book_id"], item["document_id"])


def validate_location(location, book, doc):
    """Validate neutral coordinates, without interpreting or changing progress."""
    require(isinstance(location, dict) and bool(location) and set(location) <= _LOCATION,
            "READING_LOCATION", "Use only neutral page, chapter, paragraph or encoded position coordinates.")
    require(bool(set(location) - {"edge"}), "READING_LOCATION", "An edge needs a coordinate in the document.")
    medium = (doc or {}).get("medium", book.get("medium"))
    for name, value in location.items():
        if name == "edge":
            valid = isinstance(value, str) and value in _EDGES
        elif name in {"page", "paragraph"}:
            valid = type(value) is int and value > 0
        else:
            valid = type(value) is int and value > 0 or isinstance(value, str) and bool(
                _COORDINATE.fullmatch(value) or _CHINESE_NUMBER.fullmatch(value))
            if valid and isinstance(value, str) and value.isdecimal():
                valid = int(value) > 0
            if valid and isinstance(value, str) and _CHINESE_NUMBER.fullmatch(value):
                valid = bool(value.strip("第章节卷篇部页段零〇0"))
        require(valid, "READING_LOCATION", "Coordinates need positive numbers or neutral position codes.")
    if "page" in location:
        require(medium == "pdf", "READING_LOCATION", "Physical page is a PDF coordinate; use printed_page for paper.")
        count = (doc or {}).get("page_count")
        if count is not None:
            require(type(count) is int and count > 0 and location["page"] <= count,
                    "READING_LOCATION", "Physical page exceeds the registered document.")


def verify_file(document, path):
    """Compare a caller-supplied local file with its registered fingerprint.

    Unbound files return unverified with their actual fingerprint, enabling an
    explicit later registration. No locator, title, body, path or exception text
    is returned. A matching page count alone cannot establish edition identity.
    """
    if path is None or not isinstance(path, (str, os.PathLike)):
        return {"status": "unverified"}
    raw = os.fspath(path)
    if not isinstance(raw, str) or not raw.strip() or raw.startswith(("\\\\", "//")) or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", raw):
        return {"status": "unverified"}
    try:
        candidate = Path(raw)
        # PDF fingerprint and page count must describe the same byte snapshot,
        # even if the caller replaces the path while it is being verified.
        content = candidate.read_bytes()
    except FileNotFoundError:
        return {"status": "missing"}
    except (OSError, ValueError):
        return {"status": "unverified"}
    actual = hashlib.sha256(content).hexdigest()
    bound = document.get("sha256")
    result = {"status": "unverified", "sha256": actual}
    if bound is not None and bound != actual:
        return {**result, "status": "changed"}
    if document.get("medium") == "pdf":
        try:
            import pymupdf  # Optional PDF extra; never required for opaque resources.
            with pymupdf.open(stream=content, filetype="pdf") as pdf:
                count = pdf.page_count
            if count < 1:
                return result
            result["page_count"] = count
        except (ImportError, OSError, ValueError, RuntimeError):
            return result
        if document.get("page_count") is not None and document["page_count"] != count:
            return {**result, "status": "changed"}
    if isinstance(bound, str) and _SHA.fullmatch(bound):
        result["status"] = "verified"
    return result
