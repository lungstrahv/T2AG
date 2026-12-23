"""Teacher lookup within an already scoped closing read. No storage or inference."""

from collections import Counter, defaultdict
import re
import unicodedata


_RATIO = re.compile(
    r"\\[dt]?frac\s*\{\s*([a-zA-Z0-9]{1,14})\s*\}\s*\{\s*([a-zA-Z0-9]{1,14})\s*\}"
    r"|(?<![a-zA-Z0-9_./\\:])([a-zA-Z0-9]{1,14})\s*/\s*([a-zA-Z0-9]{1,14})"
    r"(?![a-zA-Z0-9_/\\]|\.[a-zA-Z0-9_/\\])"
)
_QUOTED = re.compile(r'^[ \t]*>[^\n]*|“[^”]*”|「[^」]*」|『[^』]*』|"[^"\n]*"', re.M)
_HAN = r"\u3400-\u4dbf\u4e00-\u9fff\U00020000-\U0002fa1f"
_PAIR = re.compile(r"(?=([" + _HAN + r"]{2}))")
_WORD = re.compile(r"[^\W_" + _HAN + r"]{2,}")
_SHAPES, _TEXT, _HITS, _FORMS = 32, 24, 12, 4


def _shapes(text):
    # Renaming retains repeated letters, their case distinctions and all digits.
    for match in _RATIO.finditer(text):
        n, d, left, right = match.groups()
        fraction = (n or left) + "/" + (d or right)
        if len(fraction) > 16 or not any(c.isalpha() for c in fraction):
            continue
        letters = {}
        key = "".join(letters.setdefault(c, chr(65 + len(letters))) if c.isalpha() else c
                      for c in fraction)
        yield key, match.group()


def _signals(text):
    for key, form in _shapes(text):
        yield "shape", key, form
    for match in _WORD.finditer(text):
        form = match.group()
        if any(c.isalpha() for c in form):
            yield "word", unicodedata.normalize("NFC", form).casefold(), form
    for match in _PAIR.finditer(text):
        yield "pair", match[1], match[1]


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _rows(value):
    if isinstance(value, list):
        for index, row in enumerate(value):
            if isinstance(row, dict):
                yield index, row


def _label(value):
    return isinstance(value, str) and bool(value.strip())


def _role(actor):
    value = _mapping(actor).get("role")
    return value if value in ("teacher", "student", "system", "external") else "unknown"


def _fields(kind, data):
    # Explicit text fields only. In particular, never walk saved cursors, quoted
    # actor attestations, attachment paths, private plans or nested source refs.
    if kind in ("study_note", "reflection", "thought"):
        yield ["body"], kind, _role(data.get("provenance")), data
        if kind == "reflection":
            for i, item in _rows(data.get("reviews")):
                yield ["reviews", i, "observation"], "review", _role(item.get("reviewer")), item
    elif kind == "block":
        if data.get("status") != "planned" or data.get("presented_in"):
            # A teaching body has a pedagogical function, not a stored author.
            yield ["body"], "block", "unknown", data
        for i, item in _rows(data.get("responses")):
            yield ["responses", i, "answer"], "response", _role(item.get("student")), item
        for i, item in _rows(data.get("judgments")):
            yield ["judgments", i, "rationale"], "judgment", _role(item.get("teacher")), item
        for i, item in _rows(data.get("supplements")):
            yield ["supplements", i, "body"], "supplement", _role(item.get("actor")), item
    elif kind == "question":
        yield ["text"], "question", _role(data.get("student")), data
        for i, item in _rows(data.get("answers")):
            yield ["answers", i, "text"], "answer", _role(item.get("teacher")), item
    elif kind == "attempt":
        for i, item in _rows(data.get("answers")):
            yield ["answers", i, "text"], "attempt", _role(data.get("student")), item
    elif kind == "review":
        for i, item in _rows(data.get("ratings")):
            yield ["ratings", i, "rationale"], "judgment", _role(data.get("teacher")), item
    elif kind == "problem":
        yield ["text"], "problem", "unknown", data
    elif kind == "exercise":
        for pid, item in _mapping(data.get("problems")).items():
            yield ["problems", pid, "text"], "problem", "unknown", _mapping(item)
        for i, item in _rows(data.get("assistance")):
            yield ["assistance", i, "content"], "assistance", _role(item.get("teacher")), item


def _native(material, context):
    # Material is the existing activity reader's selection. Do not resolve a
    # link here or use an unverified legacy path to assign another writing.
    legacy = {(row["kind"], row["id"]) for _, row in _rows(material.get("legacy_candidates"))
              if _label(row.get("kind")) and _label(row.get("id"))}
    for _, row in _rows(material.get("items")):
        kind, identity, version = row.get("kind"), row.get("id"), row.get("version")
        data = _mapping(row.get("data"))
        if (not _label(kind) or not _label(identity) or type(version) is not int or version < 1
                or (kind, identity) in legacy or data.get("retired") or data.get("scope") == "global"
                or data.get("reading_id") or data.get("dialogue_id") or data.get("history_only")
                or data.get("migration_requires_reconciliation")
                or data.get("course_id") not in (None, material.get("course_id"))
                or data.get("activity_id") not in (None, material.get("activity_id"))):
            continue
        source = {"kind": kind, "id": identity, "version": version}
        evidence = data.get("evidence")
        if kind in ("thought", "reflection") and isinstance(evidence, list):
            for i, text in enumerate(evidence):
                if _label(text):
                    _context(context, source, ["evidence", i], "evidence", [text])
        for path, category, role, item in _fields(kind, data):
            text = item.get(path[-1])
            if _label(text):
                quotes = [text] if item.get("quote") is True else _QUOTED.findall(text)
                _context(context, source, path, "quote", quotes)
            yield source, path, category, role, item


def _context(context, source, path, category, texts):
    # A quoted or mixed source is only a place to look. Never add these forms
    # to the match counts or disclose the source string, even as a word hit.
    forms = defaultdict(set)
    for text in texts:
        for key, form in _shapes(text):
            forms[key].add(form)
    for key, variants in forms.items():
        context[key].append((variants, {"source": source, "path": path,
                                        "category": category, "role": "unknown"}))


def _speech(dialogue):
    if dialogue.get("status") != "available":
        return
    for i, segment in _rows(dialogue.get("segments")):
        scope = {k: segment.get(k) for k in ("host", "thread_id", "source_id")}
        start, end = segment.get("start_line", 1), segment.get("end_line")
        excluded = segment.get("excluded_lines", [])
        if (not all(map(_label, scope.values())) or not isinstance(excluded, list)
                or type(start) is not int or start < 1 or end is not None and type(end) is not int):
            continue
        excluded = {line for line in excluded if type(line) is int}
        for j, item in _rows(segment.get("messages")):
            line, role = item.get("line"), item.get("role")
            if (role not in ("user", "assistant") or type(line) is not int or line in excluded
                    or line < start or end is not None and line > end):
                continue
            path = ["segments", i, "messages", j, "text"]
            yield {**scope, "line": line}, path, "message", role, item


def _joins(rows, locations):
    # Ordinary host roles cannot identify people. Accept only explicit annotations
    # with unique IDs pointing back within the very same physical source.
    counts = Counter((scope, item["id"]) for scope, _, item in rows if _label(item.get("id")))
    prior = {}
    for scope, at, item in rows:
        identity, who, targets = item.get("id"), item.get("who"), item.get("to")
        if not _label(identity) or not _label(who) or counts[scope, identity] != 1:
            continue
        line = locations[at]["source"]["line"]
        if (not locations[at]["quote"] and isinstance(targets, list) and targets
                and all(_label(t) and (scope, t) in prior and prior[scope, t][0] < line for t in targets)):
            refs = [prior[scope, t] for t in dict.fromkeys(targets)]
            own = [i for _, i, author in refs if author == who]
            other = [i for _, i, author in refs if author != who]
            if own and other:
                yield {"at": at, "own": own, "other": other,
                       "quoted": [i for _, i, _ in refs if locations[i]["quote"]]}
        prior[scope, identity] = line, at, who


def _index(rows, *, speech=False):
    locations, annotations = [], []
    buckets = defaultdict(dict)
    for source, path, category, role, item in rows:
        text = item.get(path[-1])
        if not _label(text):
            continue
        rest = "" if item.get("quote") is True else _QUOTED.sub(" ", text)
        at = len(locations)
        locations.append({"source": source, "path": path, "category": category,
                          "role": role, "quote": not rest.strip()})
        if speech and _label(item.get("id")):
            scope = source["host"], source["thread_id"], source["source_id"]
            annotations.append((scope, at, item))
        for kind, key, form in _signals(rest):
            buckets[kind, key].setdefault(at, {})[form] = None

    # Separate budgets keep common words from displacing rare notational links.
    # Prefer matches across different types of records. Keep their witnesses
    # even when many same-type occurrences precede the first different use.
    def group(at):
        return locations[at]["category"], locations[at]["role"]

    def rank(entry):
        (kind, key), hits = entry
        if kind == "shape":
            return (0, len(hits), -len(set(map(group, hits))), key)
        return (1, -len(set(map(group, hits))), kind == "pair", len(hits), key)

    matches, used = [], Counter()
    omitted = {"matches": 0, "hits": 0, "forms": 0}
    for (kind, key), hits in sorted((e for e in buckets.items() if len(e[1]) > 1), key=rank):
        shape = kind == "shape"
        if used[shape] >= (_SHAPES if shape else _TEXT):
            omitted["matches"] += 1
            continue
        used[shape] += 1
        first = {}
        for at in hits:
            first.setdefault(group(at), at)
        chosen = sorted(list(dict.fromkeys([*first.values(), *hits]))[:_HITS])
        witnesses = []
        for at in chosen:
            forms = list(hits[at])
            omitted["forms"] += max(0, len(forms) - _FORMS)
            witnesses.append({"at": at, "forms": forms[:_FORMS]})
        skipped = len(hits) - len(chosen)
        omitted["hits"] += skipped
        matches.append({"kind": kind, "key": key, "hits": witnesses, "omitted": skipped})
    return {"locations": locations, "matches": matches, "joins": list(_joins(annotations, locations)),
            "omitted": omitted, "order": "per_source_lines" if speech and locations else "unknown"}


def reading_index(material, dialogue):
    """Use only the filtered snapshot. Never merge private and ordinary evidence."""
    context = defaultdict(list)
    native = _index(_native(_mapping(material), context))
    for match in native["matches"]:
        if match["kind"] != "shape" or match["key"] not in context:
            continue
        seen = {form for hit in match["hits"] for form in hit["forms"]}
        refs = sorted(context[match["key"]], key=lambda entry: seen.isdisjoint(entry[0]))
        match["context"] = [ref for _, ref in refs[:_HITS]]
        match["context_omitted"] = max(0, len(refs) - _HITS)
    return {"native": native, "dialogue": _index(_speech(_mapping(dialogue)), speech=True)}
