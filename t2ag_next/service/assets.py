"""Optional PDF inspection/rendering and strictly derived page-cache maintenance.

PyMuPDF is imported only when PDF work is requested. Public API references:
https://pymupdf.readthedocs.io/en/latest/document.html
https://pymupdf.readthedocs.io/en/latest/page.html

No function creates scan/session/permission facts. A PNG and a layout hint are
not evidence that a human or agent consumed a page in the current conversation.
PDF page labels are metadata, distinct from visually verified printed labels.
"""
from __future__ import annotations

from contextlib import contextmanager
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from copy import deepcopy
import hashlib
import importlib
import json
import math
import os
from pathlib import Path
import re
import stat
import struct
import tempfile
import time
import uuid
import zlib

from t2ag_next.core.journal import Journal
from t2ag_next.core.model import DomainError, get, require

_FORMAT = "t2ag.page-cache.v1"
_SHA = re.compile(r"[a-f0-9]{64}\Z")
_PNG = b"\x89PNG\r\n\x1a\n"
_REPAIRABLE = {"CACHE_IMAGE_MISSING", "CACHE_IMAGE_CORRUPT", "PNG_INVALID", "PNG_UNSUPPORTED",
               "PPI_MISSING", "PPI_MISMATCH", "PAGE_RENDER_GEOMETRY"}


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _backend():
    try:
        return importlib.import_module("pymupdf")
    except ImportError as exc:
        raise DomainError("PDF_DEPENDENCY_UNAVAILABLE", "PDF rendering requires the optional PyMuPDF dependency; core journal operations do not.") from exc


def _plain(path):
    path = Path(path).absolute()
    for ancestor in (path, *path.parents):
        if ancestor.exists() or ancestor.is_symlink():
            info = ancestor.lstat()
            require(not stat.S_ISLNK(info.st_mode) and not (getattr(info, "st_file_attributes", 0) & 0x400),
                    "CACHE_UNSAFE_PATH", "Cache/source storage cannot traverse a symlink or reparse point.")
    return path


def _source(instance, source_id):
    store = Journal(_plain(instance))
    state = store.read_state()
    source = get(state, "source", source_id)
    digest = source.get("blob_sha256")
    require(source.get("format", source.get("source_type")) == "pdf" and isinstance(digest, str) and _SHA.fullmatch(digest),
            "PDF_SOURCE_REQUIRED", "Choose a registered immutable PDF source blob.")
    expected = source.get("content_sha256", source.get("source_version"))
    require(expected in (None, digest), "PDF_SOURCE_IDENTITY", "Source content identity differs from its blob.")
    # Actual source consumption always hashes bytes, even after a metadata-only
    # journal/context recovery. This is the asset-validation boundary.
    content = store.read_blob(digest)
    return state, source, content, digest


@contextmanager
def _pdf(instance, source_id):
    backend = _backend()
    state, source, content, digest = _source(instance, source_id)
    try:
        document = backend.open(stream=content, filetype="pdf")
    except Exception as exc:
        raise DomainError("PDF_INVALID", "The verified source bytes cannot be opened as a PDF.") from exc
    try:
        require(document.is_pdf and not document.needs_pass, "PDF_LOCKED", "An unlocked PDF source is required.")
        require(not document.is_repaired, "PDF_REPAIRED", "PDF parser repaired this input; explicit source review is required before caching.")
        require(document.page_count > 0, "PDF_EMPTY", "The PDF has no pages.")
        yield document, backend, state, source, digest
    finally:
        document.close()


def _pages(indices, count):
    require(isinstance(indices, (list, tuple)) and bool(indices) and all(type(i) is int and 1 <= i <= count for i in indices),
            "PDF_PAGE_RANGE", "Use one-based physical PDF page indices within the source.")
    require(len(indices) == len(set(indices)), "PDF_DUPLICATE_PAGE", "Page indices must be unique.")
    return list(indices)


def _geometry(page, index):
    return {"pdf_page_index": index, "pdf_page_label": page.get_label() or None,
            "printed_page_label": None, "printed_label_status": "not_visually_verified",
            "width_points": float(page.rect.width), "height_points": float(page.rect.height),
            "rotation_degrees": int(page.rotation), "rendered_box": "visible PDF crop box after page rotation"}


def inspect_pdf(instance, source_id):
    with _pdf(instance, source_id) as (doc, backend, state, source, digest):
        return {"ok": True, "source_id": source_id, "source_sha256": digest,
                "source_object_version": state["objects"]["source/" + source_id]["version"],
                "physical_page_count": doc.page_count, "registered_page_count": source.get("page_count"),
                "page_count_matches_registered": source.get("page_count") in (None, doc.page_count),
                "backend": "PyMuPDF", "backend_version": backend.VersionBind,
                "content_hash_verified": True, "current_session_consumed": False}


C5_THRESHOLD = 2.2
C5_DPI = 150
# The source criterion's pixel thresholds are stated at 300 dpi (ink row >= 15 px, text line > 8 px); scaled here.
_C5_MIN_INK = 15 * C5_DPI // 300
_C5_MIN_LINE = 8 * C5_DPI // 300
_LIGHT = bytes(range(128, 256))
_C5_MAX_PIXELS = 40_000_000


def _c5_dpi(rect):
    """The C5 render density, lowered so an oversized page stays within the pixel budget."""
    area = max(float(rect.width) * float(rect.height), 1.0)
    return max(1, min(C5_DPI, int(72 * math.sqrt(_C5_MAX_PIXELS / area))))


def _c5_limits(dpi):
    """The ink and line-height pixel thresholds at the actual render density (DEV13c-5 #15, 13c-4 N3)."""
    return max(1, 15 * dpi // 300), max(1, 8 * dpi // 300)


def _c5(page):
    """The C5 raster ratio (tallest continuous ink block / median text-line height) on a grey render; a hint only.

    Known limits (source criterion §3.2.5): large display equations and headings read as layout (false alarm, the safe
    direction); a small standalone figure can be missed. It never writes a page and never proves text-only adequacy."""
    dpi = _c5_dpi(page.rect)
    try:
        pix = page.get_pixmap(dpi=dpi, colorspace=_backend().csGRAY, alpha=False)
    except Exception:
        return {"ratio": None, "threshold": C5_THRESHOLD, "hint": "render_failed", "dpi": dpi}
    samples, width = pix.samples, pix.width
    min_ink, min_line = _c5_limits(dpi)
    stride = len(samples) // pix.height
    inked = [len(samples[row * stride:row * stride + width].translate(None, _LIGHT)) >= min_ink for row in range(pix.height)]
    runs, length = [], 0
    for value in inked + [False]:
        if value:
            length += 1
        elif length:
            runs.append(length); length = 0
    lines = sorted(r for r in runs if r > min_line)
    if not lines:
        return {"ratio": None, "threshold": C5_THRESHOLD, "hint": "no_text_lines", "dpi": dpi}
    half_page = max(lines) > pix.height / 2
    if len(lines) < 3:
        # One or two blocks give no text-line median: the ratio cannot exceed the threshold. A block over half the
        # page (a whole-page figure, a dark gutter) is still layout; otherwise the ratio says nothing.
        if half_page:
            return {"ratio": None, "threshold": C5_THRESHOLD, "hint": "layout_likely", "dpi": dpi, "reason": "a block taller than half the page"}
        return {"ratio": None, "threshold": C5_THRESHOLD, "hint": "too_few_text_lines", "dpi": dpi}
    median = lines[len(lines) // 2] if len(lines) % 2 else (lines[len(lines) // 2 - 1] + lines[len(lines) // 2]) / 2
    ratio = round(max(lines) / median, 2)
    return {"ratio": ratio, "threshold": C5_THRESHOLD, "dpi": dpi, "pixel_limits": {"min_ink": min_ink, "min_line": min_line},
            "hint": "layout_likely" if ratio > C5_THRESHOLD or half_page else "text_only_candidate",
            "source_suggestion": f"C5:ratio_{ratio}_thr_{C5_THRESHOLD}",
            "limits": "Display equations and headings read as layout; a small standalone figure can be missed. A candidate needs the learner's confirmation after seeing the page (C4) before it is text-only."}


def _layout(page, index):
    text = page.get_text("text")
    blocks = page.get_text("blocks")
    drawings = page.get_drawings()
    images = page.get_images(full=True)
    # A scanned page is a whole-page image (margins, crop, rotation or a hidden OCR layer aside): the image itself says
    # nothing about layout (B3-07). Coverage is measured against the visible page in both orientations.
    visible = [page.cropbox, page.rect]
    def coverage(rect):
        return max(float((rect & box).get_area()) / max(float(box.get_area()), 1.0) for box in visible)
    rects = [r for img in images for r in page.get_image_rects(img[0])]
    scanned = bool(rects) and max(coverage(r) for r in rects) >= 0.95
    # Any other, smaller image is a picture on the page and still counts at the object layer (second X check N1).
    other_images = any(coverage(r) < 0.95 for r in rects) or (images and not rects)
    hints = []
    if scanned:
        hints.append("scanned_page")
        if text.strip():
            hints.append("text_layer_present")
    if other_images or (images and not scanned):
        hints.append("embedded_images")
    if drawings:
        hints.append("vector_graphics_or_rules")
    if page.rotation:
        hints.append("rotated_page")
    if not text.strip() and not scanned:
        hints.append("no_extractable_text")
    c5 = _c5(page)
    object_layout = [h for h in hints if h not in ("scanned_page", "text_layer_present")]
    return {**_geometry(page, index), "machine_extracted_text": text,
            "text_status": "machine_extracted_unverified", "text_block_count": len(blocks),
            "embedded_image_count": len(images), "vector_path_count": len(drawings),
            "layout_hints": hints, "c5": c5,
            "layout_critical": True if object_layout or c5["hint"] == "layout_likely" else "unknown",
            "requires_visual_review": True, "current_session_consumed": False,
            "limitation": "No layout hints does not prove text-only adequacy; equations, reading order and printed labels require source review. "
                          "Only a C4 judgment the learner confirmed after seeing the page makes it text-only."}


def layout_scan(instance, source_id, page_indices):
    with _pdf(instance, source_id) as (doc, _, _, _, digest):
        pages = [_layout(doc.load_page(index - 1), index) for index in _pages(page_indices, doc.page_count)]
        return {"ok": True, "source_id": source_id, "source_sha256": digest,
                "content_hash_verified": True, "pages": pages, "teaching_scan_complete": False}


def verify_ppi(image_bytes, page_width_points, page_height_points, requested_dpi):
    """Check real PNG dimensions/DPI against the measured visible PDF rectangle."""
    require(isinstance(image_bytes, bytes) and image_bytes.startswith(_PNG), "PNG_INVALID", "Expected PNG bytes.")
    require(all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x > 0
                for x in (page_width_points, page_height_points, requested_dpi)), "PPI_INPUT", "Positive finite geometry and DPI are required.")
    offset, dimensions, ppm, ended = 8, None, None, False
    compressed, channels = [], None
    while offset + 12 <= len(image_bytes):
        size = struct.unpack(">I", image_bytes[offset:offset + 4])[0]
        kind = image_bytes[offset + 4:offset + 8]
        end = offset + 12 + size
        require(end <= len(image_bytes), "PNG_INVALID", "Truncated PNG chunk.")
        payload = image_bytes[offset + 8:offset + 8 + size]
        checksum = struct.unpack(">I", image_bytes[offset + 8 + size:end])[0]
        require(zlib.crc32(kind + payload) & 0xffffffff == checksum, "PNG_INVALID", "PNG checksum mismatch.")
        if kind == b"IHDR":
            require(offset == 8 and dimensions is None and len(payload) == 13, "PNG_INVALID", "PNG needs one first valid header.")
            dimensions = struct.unpack(">II", payload[:8])
            depth, color, compression, filtering, interlace = payload[8:]
            channels = {0: 1, 2: 3, 4: 2, 6: 4}.get(color)
            require(depth == 8 and channels and compression == filtering == interlace == 0,
                    "PNG_UNSUPPORTED", "PPI verification accepts noninterlaced 8-bit grayscale/RGB PNGs.")
            require(0 < dimensions[0] * dimensions[1] <= 40000000, "PIXEL_LIMIT", "PNG dimensions exceed the verifier pixel limit.")
        elif kind == b"pHYs":
            require(len(payload) == 9, "PNG_INVALID", "Invalid PNG density metadata.")
            x, y, unit = struct.unpack(">IIB", payload)
            if unit == 1:
                ppm = (x, y)
        elif kind == b"IDAT":
            require(dimensions is not None, "PNG_INVALID", "PNG image data precedes its header.")
            compressed.append(payload)
        elif kind == b"IEND":
            ended = True
            require(size == 0 and end == len(image_bytes), "PNG_INVALID", "Unexpected trailing PNG content.")
            break
        offset = end
    require(ended and dimensions and min(dimensions) > 0, "PNG_INVALID", "Complete PNG header and end marker are required.")
    require(ppm, "PPI_MISSING", "PNG physical DPI metadata is required.")
    width, height = dimensions
    require(bool(compressed), "PNG_INVALID", "PNG image data is missing.")
    stride = width * channels + 1
    try:
        decoder = zlib.decompressobj()
        pixels = decoder.decompress(b"".join(compressed), height * stride + 1)
        require(decoder.eof and not decoder.unused_data and len(pixels) == height * stride
                and all(pixels[row * stride] <= 4 for row in range(height)), "PNG_INVALID", "PNG pixel rows are incomplete or malformed.")
    except zlib.error as exc:
        raise DomainError("PNG_INVALID", "PNG pixel stream cannot be decoded.") from exc
    dpi_x, dpi_y = ppm[0] * .0254, ppm[1] * .0254
    require(abs(dpi_x - requested_dpi) <= .1 and abs(dpi_y - requested_dpi) <= .1,
            "PPI_MISMATCH", "PNG physical density differs from requested DPI.")
    require(abs(width - page_width_points * requested_dpi / 72) <= 1.1 and
            abs(height - page_height_points * requested_dpi / 72) <= 1.1,
            "PAGE_RENDER_GEOMETRY", "PNG does not cover the expected whole visible PDF page at this DPI.")
    return {"ok": True, "width_pixels": width, "height_pixels": height,
            "png_dpi_x": round(dpi_x, 4), "png_dpi_y": round(dpi_y, 4),
            "effective_ppi_x": round(width * 72 / page_width_points, 4),
            "effective_ppi_y": round(height * 72 / page_height_points, 4), "requested_dpi": requested_dpi,
            "whole_visible_page_geometry_verified": True, "visual_readability_verified": False}


def _cache(instance):
    root = _plain(Journal(instance).root)
    cache = _plain(root / "derived/page-cache")
    require(cache.is_relative_to(root), "CACHE_UNSAFE_PATH", "Cache must be inside the selected instance derived directory.")
    return cache


def _atomic(path, content):
    _plain(path)
    temporary = path.with_name(".pending-" + uuid.uuid4().hex)
    with temporary.open("xb") as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    if os.name != "nt":
        handle = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(handle)
        finally:
            os.close(handle)


def _parameters(source_sha256, index, dpi, backend_version):
    return {"source_sha256": source_sha256, "pdf_page_index": index, "dpi": dpi,
            "render_profile": f"pdf-{dpi}dpi-rgb-v1", "backend": "PyMuPDF", "backend_version": backend_version, "colorspace": "RGB", "alpha": False}


def _index(cache):
    path = _plain(cache / "index.json")
    if not path.exists():
        return {"format": _FORMAT, "entries": {}}
    try:
        value = json.loads(path.read_text(encoding="utf-8"), parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
    except (ValueError, OSError) as exc:
        raise DomainError("CACHE_INDEX_INVALID", "Derived cache index is unreadable; no files were deleted.") from exc
    require(isinstance(value, dict) and value.get("format") == _FORMAT and isinstance(value.get("entries"), dict),
            "CACHE_INDEX_INVALID", "Cache index format differs.")
    for cache_key, record in value["entries"].items():
        require(isinstance(cache_key, str) and _SHA.fullmatch(cache_key) and isinstance(record, dict),
                "CACHE_INDEX_INVALID", "Cache identity is invalid.")
        params = record.get("parameters")
        require(isinstance(params, dict) and set(params) == {"source_sha256", "pdf_page_index", "dpi", "render_profile", "backend", "backend_version", "colorspace", "alpha"}
                and isinstance(params.get("source_sha256"), str) and _SHA.fullmatch(params["source_sha256"])
                and type(params.get("pdf_page_index")) is int and params["pdf_page_index"] > 0
                and type(params.get("dpi")) is int and 200 <= params["dpi"] <= 600
                and params.get("render_profile") == f"pdf-{params['dpi']}dpi-rgb-v1"
                and params.get("backend") == "PyMuPDF" and isinstance(params.get("backend_version"), str)
                and bool(params["backend_version"]) and params.get("colorspace") == "RGB" and params.get("alpha") is False
                and _digest(params) == cache_key and record.get("file") == cache_key + ".png"
                and isinstance(record.get("sha256"), str) and _SHA.fullmatch(record["sha256"])
                and type(record.get("bytes")) is int and record["bytes"] >= 0,
                "CACHE_INDEX_INVALID", "Cache record identity/path/hash metadata differs.")
        require(isinstance(record.get("geometry"), dict), "CACHE_INDEX_INVALID", "Cache page geometry is missing.")
        _plain(cache / record["file"])
    return value


def _image(cache, record):
    path = _plain(cache / record["file"])
    require(path.is_file(), "CACHE_IMAGE_MISSING", "Cached page image is missing.")
    data = path.read_bytes()
    require(len(data) == record["bytes"] and hashlib.sha256(data).hexdigest() == record["sha256"],
            "CACHE_IMAGE_CORRUPT", "Cached page image differs from its manifest.")
    return data


def _peak_memory_bytes():
    """Process high-water RSS, not an estimate of Python allocations."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            class Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                    (name, ctypes.c_size_t) for name in ("PeakWorkingSetSize", "WorkingSetSize",
                    "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                    "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
            counters = Counters()
            counters.cb = ctypes.sizeof(counters)
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.GetCurrentProcess.restype = wintypes.HANDLE
            api = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
            api.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
            if api(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
                return counters.PeakWorkingSetSize
        else:
            import resource
            import sys
            value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            return value if sys.platform == "darwin" else value * 1024
    except (ImportError, OSError, AttributeError):
        pass
    return None


@contextmanager
def _cache_lock(cache, timings, phase):
    requested = time.perf_counter()
    with Journal(cache)._lock():
        acquired = time.perf_counter()
        row = {"phase": phase, "requested": requested, "acquired": acquired}
        try:
            yield
        finally:
            row.update(released=time.perf_counter(), wait_seconds=acquired - requested)
            row["held_seconds"] = row["released"] - acquired
            timings.append(row)


def _render_candidate(content, number, dpi, target):
    """Worker owns its document and candidate; it never opens a journal/index."""
    started = time.perf_counter()
    backend = _backend()
    try:
        with backend.open(stream=content, filetype="pdf") as doc:
            page = doc.load_page(number - 1)
            data = page.get_pixmap(dpi=dpi, colorspace=backend.csRGB, alpha=False).tobytes("png")
            check = verify_ppi(data, page.rect.width, page.rect.height, dpi)
        with open(target, "xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        return {"ok": True, "path": target, "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data), "ppi": check, "pdf_page_index": number,
                "started": started, "finished": time.perf_counter(), "pid": os.getpid(),
                "process_peak_rss_bytes": _peak_memory_bytes()}
    except Exception as error:
        return {"ok": False, "code": getattr(error, "code", "PDF_RENDER_FAILED"),
                "message": str(error), "pdf_page_index": number, "started": started,
                "finished": time.perf_counter(), "pid": os.getpid(),
                "process_peak_rss_bytes": _peak_memory_bytes()}


def _compute_candidates(content, jobs, workers):
    if workers == 1:
        return [_render_candidate(content, *job) for job in jobs]
    # Bound submitted source-byte copies as well as live document handles.
    results, pending, remaining = [], {}, iter(jobs)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        def submit():
            job = next(remaining, None)
            if job is not None:
                try:
                    pending[pool.submit(_render_candidate, content, *job)] = job[0]
                except Exception as error:
                    for missed in (job, *remaining):
                        results.append({"ok": False, "code": "PDF_WORKER_FAILED", "message": str(error),
                                        "pdf_page_index": missed[0]})
        for _ in range(workers):
            submit()
        while pending:
            finished, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in finished:
                number = pending.pop(future)
                try:
                    results.append(future.result())
                except Exception as error:
                    results.append({"ok": False, "code": "PDF_WORKER_FAILED", "message": str(error),
                                    "pdf_page_index": number})
                # A broken pool cannot accept replacements. Record the remaining
                # pages explicitly; the caller can run the ordinary serial path.
                submit()
    return results


def _registered_candidates(instance, state, source_id, pages, numbers, scratch):
    """Read canonical PNGs without a cache lock, using complete render provenance.

    Legacy profile/DPI fields alone do not identify an engine version. They
    remain readable but do not qualify for this optimization. Rejections are
    diagnostics about reuse only, never new source or page facts.
    """
    from t2ag_next.domains.course.learning import validate_current_page

    store, candidates, rejected = Journal(instance), {}, []
    for number in numbers:
        head = get(state, "page_head", f"{source_id}/{number}", False)
        if not head:
            continue
        identity = head.get("page_id")
        try:
            page = validate_current_page(state, identity)
            require(page.get("source_id") == source_id and page.get("pdf_page_index") == number,
                    "REGISTERED_RENDER_IDENTITY", "The current registered page belongs to another source or physical page.")
            params, geometry = pages[number]["parameters"], pages[number]["geometry"]
            require(page.get("render_parameters") == params,
                    "REGISTERED_RENDER_PROVENANCE", "Exact source, physical page, engine/version and render configuration evidence is required.")
            require(page.get("render_profile") == params["render_profile"] and page.get("ppi") == params["dpi"]
                    and page.get("media_box_points") == [geometry["width_points"], geometry["height_points"]],
                    "REGISTERED_RENDER_GEOMETRY", "Registered geometry and density must match the whole current PDF page.")
            digest = page.get("render_blob_sha256")
            require(isinstance(digest, str) and _SHA.fullmatch(digest),
                    "REGISTERED_RENDER_MISSING", "This current page has no canonical PNG.")
            # read_blob takes the instance lock. This entire function runs
            # after cache lookup released its lock and before publication.
            data = store.read_blob(digest)
            check = verify_ppi(data, geometry["width_points"], geometry["height_points"], params["dpi"])
            require(page.get("render_bytes") == len(data)
                    and page.get("pixel_width") == check["width_pixels"]
                    and page.get("pixel_height") == check["height_pixels"],
                    "REGISTERED_RENDER_GEOMETRY", "Canonical PNG bytes and dimensions differ from their page registration.")
            target = Path(scratch) / f"registered-{number}.png"
            _atomic(target, data)
            candidates[number] = {"ok": True, "path": str(target), "sha256": digest, "bytes": len(data),
                "origin": "registered_page", "registered_page_id": identity,
                "registered_page_version": state["objects"][f"page/{identity}"]["version"],
                "registered_head_version": state["objects"][f"page_head/{source_id}/{number}"]["version"]}
        except DomainError as error:
            rejected.append({"pdf_page_index": number, "page_id": identity, "code": error.code,
                             "message": error.message})
    return candidates, rejected


def _registration_render(record):
    """Candidate page.register fields, not registration or source-consumption evidence."""
    return {"render_blob_sha256": record["sha256"], "render_bytes": record["bytes"],
            "render_profile": record["parameters"]["render_profile"],
            "render_parameters": deepcopy(record["parameters"]),
            "pixel_width": record["ppi"]["width_pixels"], "pixel_height": record["ppi"]["height_pixels"],
            "media_box_points": [record["geometry"]["width_points"], record["geometry"]["height_points"]],
            "ppi": record["parameters"]["dpi"]}


def prewarm_pages(instance, source_id, page_indices, *, dpi=300, max_pixels=40000000, repair=False,
                  workers=1, memory_budget_mb=256):
    require(type(dpi) is int and 200 <= dpi <= 600, "PPI_RANGE", "Use 300 DPI by default; explicit profiles may range from 200 to 600 DPI.")
    require(type(max_pixels) is int and 0 < max_pixels <= 40000000, "PIXEL_LIMIT", "Use a render limit of one to forty million pixels.")
    require(type(repair) is bool, "CACHE_REPAIR", "Cache repair must be an explicit boolean.")
    require(type(workers) is int and 1 <= workers <= 32, "RENDER_WORKERS", "Use one to 32 render workers; one disables concurrency.")
    require(type(memory_budget_mb) is int and memory_budget_mb > 0, "RENDER_MEMORY", "Provide a positive memory budget in MiB.")
    started, locks = time.perf_counter(), []
    cache = _cache(instance)
    cache.mkdir(parents=True, exist_ok=True)
    with _pdf(instance, source_id) as (doc, backend, state, _, digest), \
            tempfile.TemporaryDirectory(prefix=".hits-", dir=cache) as hit_scratch:
        indices = _pages(page_indices, doc.page_count)
        # Validate every requested geometry before starting any rendering.
        pages, hits, hit_candidates, missing, repairs = {}, {}, {}, [], set()
        for number in indices:
            page = doc.load_page(number - 1)
            pixels = math.ceil(page.rect.width * dpi / 72) * math.ceil(page.rect.height * dpi / 72)
            require(pixels <= max_pixels, "PIXEL_LIMIT", "Requested whole-page rendering exceeds the explicit pixel limit.")
            params = _parameters(digest, number, dpi, backend.VersionBind)
            pages[number] = {"parameters": params, "geometry": _geometry(page, number), "pixels": pixels}
        # Only immutable verified source bytes cross a process boundary.
        content = Journal(instance).read_blob(digest)
        with _cache_lock(cache, locks, "lookup"):
            index = _index(cache)
            for number in indices:
                spec = pages[number]
                identity = _digest(spec["parameters"])
                old = index["entries"].get(identity)
                if old:
                    try:
                        data = _image(cache, old)
                        geometry = spec["geometry"]
                        verify_ppi(data, geometry["width_points"], geometry["height_points"], dpi)
                    except DomainError as exc:
                        if not repair or exc.code not in _REPAIRABLE:
                            raise
                        old = None
                        repairs.add(number)
                if old:
                    hits[number] = deepcopy(old)
                    # A short-lived verified copy survives cache GC without
                    # holding either lock during subsequent work.
                    target = Path(hit_scratch) / f"{number}.png"
                    _atomic(target, data)
                    hit_candidates[number] = {"ok": True, "path": str(target),
                                              "sha256": old["sha256"], "bytes": old["bytes"]}
                else:
                    missing.append(number)
        registered, rejected_registered = _registered_candidates(instance, state, source_id, pages, missing, hit_scratch)
        missing = [number for number in missing if number not in registered]
        per_worker = max((pages[n]["pixels"] * 16 + len(content) + 32 * 1024 * 1024 for n in missing), default=1)
        actual_workers = min(workers, max(1, len(missing)), max(1, memory_budget_mb * 1024 * 1024 // per_worker))
        results, records, recomputed, published = [], [], 0, 0
        with tempfile.TemporaryDirectory(prefix=".render-", dir=cache) as scratch:
            jobs = [(n, dpi, str(Path(scratch) / f"{n}.png")) for n in missing]
            try:
                results = _compute_candidates(content, jobs, actual_workers)
            except (OSError, RuntimeError) as error:
                results = [{"ok": False, "code": "PDF_WORKER_FAILED", "message": str(error),
                            "pdf_page_index": number} for number in missing]
            candidates = {**registered, **{row["pdf_page_index"]: row for row in results}}
            # Reload the latest index, preserving other writers' increments. GC
            # retains its existing cache -> journal lock order; we hold no journal lock.
            with _cache_lock(cache, locks, "publish"):
                index = _index(cache)
                for number in indices:
                    spec, candidate = pages[number], candidates.get(number)
                    identity = _digest(spec["parameters"])
                    old = index["entries"].get(identity)
                    if old:
                        try:
                            data = _image(cache, old)
                            check = verify_ppi(data, spec["geometry"]["width_points"], spec["geometry"]["height_points"], dpi)
                        except DomainError as error:
                            if not repair or error.code not in _REPAIRABLE:
                                raise
                            old = None
                            repairs.add(number)
                    if old:
                        require(not candidate or not candidate["ok"] or old["sha256"] == candidate["sha256"],
                                "CACHE_CONTENT_CONFLICT", "The same cache key has different validated image bytes; no image was overwritten.")
                        record = deepcopy(old)
                        record["reused"] = True
                        record["reuse_origin"] = "cache"
                    else:
                        # A valid hit can be evicted between lookup and publish.
                        # Restore the verified private copy without rendering in a lock.
                        if candidate is None and number in hits:
                            candidate = hit_candidates[number]
                            recomputed += 1
                        if not candidate or not candidate["ok"]:
                            records.append({"pdf_page_index": number, "status": "failed", **(candidate or {
                                "ok": False, "code": "PDF_WORKER_FAILED", "message": "No candidate returned."})})
                            continue
                        data = Path(candidate["path"]).read_bytes()
                        require(hashlib.sha256(data).hexdigest() == candidate["sha256"] and len(data) == candidate["bytes"],
                                "CACHE_CANDIDATE_CHANGED", "A rendered candidate changed before publication.")
                        check = verify_ppi(data, spec["geometry"]["width_points"], spec["geometry"]["height_points"], dpi)
                        record = {"parameters": spec["parameters"], "file": identity + ".png", "sha256": candidate["sha256"],
                                  "bytes": len(data), "created_at_unix": time.time(), "geometry": spec["geometry"],
                                  "ppi": check, "source_object_version": state["objects"]["source/" + source_id]["version"]}
                        _atomic(cache / record["file"], data)
                        index["entries"][identity] = record
                        _atomic(cache / "index.json", json.dumps(index, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False).encode() + b"\n")
                        published += 1
                        record = deepcopy(record)
                        record["reused"] = candidate.get("origin") == "registered_page" or number in hits
                        record["reuse_origin"] = candidate.get("origin", "cache" if number in hits else None)
                        if candidate.get("origin") == "registered_page":
                            record.update({name: candidate[name] for name in (
                                "registered_page_id", "registered_page_version", "registered_head_version")})
                    record.update(ok=True, status="passed", cache_key=identity, cache_path=str(cache / record["file"]), ppi=check, repaired=number in repairs,
                              printed_page_label=None, current_session_consumed=False, teaching_scan_complete=False)
                    record["page_registration_render"] = _registration_render(record)
                    records.append(record)
        intervals = [{k: v for k, v in row.items() if k not in {"path", "sha256", "bytes", "ppi", "message"}} for row in results]
        return {"ok": all(row["ok"] for row in records), "source_sha256": digest, "content_hash_verified": True, "pages": records,
                "authority": "derived_render_cache", "teaching_scan_complete": False,
                "delivery_authorization": "not_granted; recheck current activity before actual delivery",
                "metrics": {"workers_requested": workers, "workers_used": actual_workers,
                            "memory_budget_mb": memory_budget_mb, "estimated_worker_bytes": per_worker,
                            "cache_hits": len(hits), "rendered_pages": len(results), "recomputed_pages": 0,
                            "registered_image_candidates": len(registered),
                            "registered_image_reuses": sum(row.get("reuse_origin") == "registered_page" for row in records),
                            "registered_image_rejections": rejected_registered,
                            "restored_evicted_hits": recomputed,
                            "published_pages": published,
                            "failed_pages": [row["pdf_page_index"] for row in records if not row["ok"]],
                            "compute_intervals": intervals, "cache_lock_intervals": locks,
                            "parent_process_peak_rss_bytes": _peak_memory_bytes(),
                            "memory_scope": "per-process lifetime high-water RSS; not simultaneous aggregate peak",
                            "wall_seconds": time.perf_counter() - started},
                "canonical_blob_installation": "not performed; a verified page-registration consumer may install the PNG separately"}


def inspect_cache(instance):
    cache = _cache(instance)
    if not cache.exists():
        return {"ok": True, "cache_root": str(cache), "entries": [], "unmanaged_files": []}
    with Journal(cache)._lock():
        index = _index(cache)
        rows = []
        for identity, record in index["entries"].items():
            data = _image(cache, record)
            geometry = record.get("geometry", {})
            check = verify_ppi(data, geometry.get("width_points"), geometry.get("height_points"), record["parameters"].get("dpi"))
            rows.append({"cache_key": identity, **deepcopy(record), "ppi": check})
        managed = {record["file"] for record in index["entries"].values()} | {"index.json", ".writer.lock"}
        return {"ok": True, "cache_root": str(cache), "entries": rows,
                "unmanaged_files": sorted(path.name for path in cache.iterdir() if path.name not in managed),
                "authority": "derived_render_cache", "teaching_scan_complete": False}


def _pinned_pages(state):
    result = set()
    for entity in state["objects"].values():
        data = entity["data"]
        if entity["kind"] != "activity" or data.get("status") in {"completed", "closed_incomplete"}:
            continue
        require(not data.get("legacy_preparation_id") or data.get("scope_id"), "CACHE_PIN_UNRESOLVED", "Reconcile current legacy preparation before deciding which pages may be evicted.")
        if not data.get("scope_id"):
            continue
        scope = get(state, "scope", data["scope_id"])
        for page_id in scope.get("page_ids", []):
            page = get(state, "page", page_id)
            source = get(state, "source", page["source_id"])
            if source.get("blob_sha256"):
                result.add((source["blob_sha256"], page["pdf_page_index"]))
    return result


def _rebuildable_sources(store, state, selected, index):
    if not selected:
        return []
    backend = _backend()
    sources = {e["data"].get("blob_sha256") for e in state["objects"].values()
               if e["kind"] == "source" and e["data"].get("format", e["data"].get("source_type")) == "pdf"}
    documents, verified = {}, []
    try:
        for row in selected:
            record = index["entries"][row["cache_key"]]
            params = record["parameters"]
            sha = params["source_sha256"]
            require(sha in sources and params["backend_version"] == backend.VersionBind,
                    "CACHE_NOT_REBUILDABLE", "The registered source and exact rendering backend must still be available.")
            if sha not in documents:
                # We hold the journal writer lock already; read_blob would
                # reacquire it. This is its same strong content verifier.
                signature = store._blob_stat(sha)
                content = store._verify_blob(sha, return_bytes=True)
                require(store._blob_stat(sha) == signature, "BLOB_CHANGED", "Source changed during rebuildability validation.")
                try:
                    doc = backend.open(stream=content, filetype="pdf")
                except Exception as exc:
                    raise DomainError("CACHE_NOT_REBUILDABLE", "Cached source cannot be opened for reconstruction.") from exc
                documents[sha] = doc
                require(doc.is_pdf and not doc.needs_pass and not doc.is_repaired, "CACHE_NOT_REBUILDABLE", "Cached source is locked or requires repair.")
                verified.append({"sha256": sha, "bytes": len(content), "stat_signature": signature, "content_hash_verified": True})
            doc = documents[sha]
            number = params["pdf_page_index"]
            require(1 <= number <= doc.page_count, "CACHE_NOT_REBUILDABLE", "Cached physical page no longer resolves.")
            page = doc.load_page(number - 1)
            verify_ppi(_image(store.root / "derived/page-cache", record), page.rect.width, page.rect.height, params["dpi"])
        return sorted(verified, key=lambda row: row["sha256"])
    finally:
        for doc in documents.values():
            doc.close()


def gc_cache(instance, *, keep_keys=(), older_than_seconds=86400, dry_run=True, expected_plan_sha256=None):
    require(type(dry_run) is bool, "CACHE_DRY_RUN", "Cache dry_run must be an explicit boolean.")
    require(isinstance(keep_keys, (list, tuple, set)) and all(isinstance(key, str) and _SHA.fullmatch(key) for key in keep_keys),
            "CACHE_KEEP_KEYS", "Keep identities must be cache SHA-256 keys.")
    require(isinstance(older_than_seconds, (int, float)) and not isinstance(older_than_seconds, bool)
            and math.isfinite(older_than_seconds) and older_than_seconds >= 0, "CACHE_AGE", "Cache age must be nonnegative.")
    cache = _cache(instance)
    if not cache.exists():
        return {"ok": True, "dry_run": dry_run, "deleted": [], "candidates": [], "plan_sha256": None}
    store = Journal(instance)
    # Cache first, then journal: prewarming never holds the journal lock while
    # waiting for the cache lock. Hold both during GC so a concurrent activity
    # cannot acquire a new page pin between selection and physical deletion.
    with Journal(cache)._lock(), store._lock():
        index = _index(cache)
        state, _, _, _ = store._read_locked()
        pinned = _pinned_pages(state)
        now = time.time()
        selected = []
        for identity, record in sorted(index["entries"].items()):
            params = record["parameters"]
            born = record.get("created_at_unix")
            require(isinstance(born, (int, float)) and not isinstance(born, bool) and math.isfinite(born), "CACHE_INDEX_INVALID", "Cache creation time is invalid.")
            if identity not in keep_keys and (params.get("source_sha256"), params.get("pdf_page_index")) not in pinned and now - born >= older_than_seconds:
                _image(cache, record)  # exact owned bytes verified before deletion
                selected.append({"cache_key": identity, "file": record["file"], "sha256": record["sha256"], "bytes": record["bytes"]})
        sources = _rebuildable_sources(store, state, selected, index)
        plan = {"cache_root": str(cache), "index_sha256": _digest(index), "state_revision": state["revision"],
                "keep_keys": sorted(keep_keys), "older_than_seconds": older_than_seconds, "candidates": selected, "verified_sources": sources}
        plan_sha = _digest(plan)
        receipt_path = None
        if not dry_run:
            require(expected_plan_sha256 == plan_sha, "CACHE_PLAN_CHANGED", "Recompute the cache deletion plan after any cache or reference change.")
            receipt_path = cache / ("gc-" + plan_sha + ".json")
            receipt = {"format": "t2ag.cache-eviction.v1", "plan": plan, "plan_sha256": plan_sha,
                       "status": "prepared", "started_at_unix": time.time(), "deleted": [], "canonical_blobs_untouched": True}
            _atomic(receipt_path, json.dumps(receipt, sort_keys=True, indent=2).encode() + b"\n")
            require(all(store._blob_stat(source["sha256"]) == source["stat_signature"] for source in sources),
                    "BLOB_CHANGED", "A reconstruction source changed before cache eviction.")
            # All candidates and containment were validated above. Never recurse,
            # follow links, touch canonical blobs, or remove unmanaged files.
            for row in selected:
                index["entries"].pop(row["cache_key"])
            # Publish removal from the derived index first. An interrupted
            # unlink leaves an unmanaged residue, never an index falsely
            # asserting that a deleted page still exists. inspect_cache reports
            # residues; future GC does not recursively erase unknown files.
            _atomic(cache / "index.json", json.dumps(index, ensure_ascii=False, sort_keys=True, indent=2).encode() + b"\n")
            for row in selected:
                try:
                    _plain(cache / row["file"]).unlink()
                except OSError as exc:
                    raise DomainError("CACHE_GC_PARTIAL", "Cache index updated; an image remains as an unmanaged residue.",
                                      {"file": row["file"], "canonical_blobs_untouched": True}) from exc
                receipt["deleted"].append(row["cache_key"])
            receipt.update(status="completed", completed_at_unix=time.time())
            _atomic(receipt_path, json.dumps(receipt, sort_keys=True, indent=2).encode() + b"\n")
        return {"ok": True, "dry_run": dry_run, "candidates": selected,
                "deleted": [] if dry_run else [row["cache_key"] for row in selected], "plan_sha256": plan_sha,
                "pinned_active_pages": len(pinned), "canonical_blobs_untouched": True, "verified_sources": sources,
                "receipt_path": str(receipt_path) if receipt_path else None}
