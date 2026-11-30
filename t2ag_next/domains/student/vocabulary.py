"""EG vocabulary: attributed placement, derived root families and private views.

The planner is pure. Anki I/O is available only through the two explicit adapter
functions at the end of this module; no domain action or render calls them.
Encounters, settled words and root lessons are practice records, not mastery.
"""
from copy import deepcopy
from datetime import date, timedelta
import hashlib
import html
from html.parser import HTMLParser
import json
import re
import unicodedata
from urllib.request import Request, urlopen

from t2ag_next.core.anki_config import DEFAULT_DECKS
from t2ag_next.core.model import DomainError, fields, get, parse_json, put, require
from t2ag_next.core.localization import resolve_language
from t2ag_next.core.digests import digest
from t2ag_next.domains.common import _read


ACTIONS = {"vocabulary.import_legacy", "vocabulary.inbox.import", "vocabulary.word.settle",
           "vocabulary.root.decide", "vocabulary.root.graduate", "vocabulary.anki.record"}
ENTITY_KINDS = {"vocabulary"}
GOAL_FIELDS = {"words_settled_year", "weekly_settle_min", "roots_graduated_year"}
PLACEMENT_FIELDS = {"gloss", "gloss_language", "gloss_zh", "root_verdict", "roots", "trap", "niche"}


def legacy_goals(engagement):
    """Recover only the three explicit old integer goals, not general YAML."""
    value = engagement.get("goals", engagement.get("legacy_fields", {}).get("goals", {}))
    if isinstance(value, dict):
        return deepcopy(value)
    body = engagement.get("original_body", "")
    require(isinstance(body, str), "VOCAB_GOALS", "Unknown preserved goals need their original frontmatter.")
    lines = body.splitlines()
    require(lines and lines[0].strip() == "---" and "---" in [line.strip() for line in lines[1:]], "VOCAB_GOALS", "Unknown preserved goals need their original frontmatter.")
    end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    headers = [i for i in range(1, end) if re.fullmatch(r"goals:\s*", lines[i])]
    require(len(headers) == 1, "VOCAB_GOALS", "Use one explicit goals block in the preserved frontmatter.")
    result = {}
    for line in lines[headers[0] + 1:end]:
        if line and not line[0].isspace(): break
        if not line.strip(): continue
        match = re.fullmatch(r"[ \t]+(words_settled_year|weekly_settle_min|roots_graduated_year):[ \t]*(\d+)[ \t]*", line)
        require(match is not None and match[1] not in result, "VOCAB_GOALS", "Unrecognized or duplicated preserved goal values remain unresolved.")
        result[match[1]] = int(match[2])
    require(set(result) == GOAL_FIELDS, "VOCAB_GOALS", "Keep unknown goals unresolved; do not fill missing legacy targets.")
    return result


def _text(value, name, empty=False):
    require(isinstance(value, str) and (empty or bool(value.strip())) and "\0" not in value,
            "VOCAB_TEXT", f"{name} must be text.")
    return value


def _day(value):
    _text(value, "date")
    try:
        require(date.fromisoformat(value).isoformat() == value, "VOCAB_DATE", "Use the actual YYYY-MM-DD date.")
    except ValueError as exc:
        raise DomainError("VOCAB_DATE", "Use the actual YYYY-MM-DD date.") from exc
    return value


def word_gloss(word):
    """Read one current meaning without converting the original word record."""
    pair_present = "gloss" in word or "gloss_language" in word
    require(not (pair_present and "gloss_zh" in word), "VOCAB_GLOSS",
            "A word must have one current meaning: gloss/gloss_language or legacy gloss_zh.")
    if pair_present:
        require("gloss" in word and "gloss_language" in word, "VOCAB_GLOSS",
                "gloss and gloss_language must be provided together.")
        require(word["gloss_language"] in ("zh", "en"), "VOCAB_GLOSS",
                "gloss_language must be zh or en.")
        return {"gloss": _text(word["gloss"], "gloss"), "gloss_language": word["gloss_language"]}
    if "gloss_zh" in word:
        # Imported inbox rows could carry an empty or null legacy field. Keep
        # that raw shape in storage/export, while displaying no meaning yet.
        value = "" if word["gloss_zh"] is None else _text(word["gloss_zh"], "gloss_zh", empty=True)
        return {"gloss": value, "gloss_language": "zh"}
    return {"gloss": "", "gloss_language": None}


def _word_key(word):
    return unicodedata.normalize("NFC", _text(word, "word")).strip().casefold()


def _word_id(word):
    return "W-" + hashlib.sha256(_word_key(word).encode()).hexdigest()[:24]


def _actor(request, judgment=False):
    actor = request.get("actor", {})
    fields(actor, "role", "source", "text")
    _text(actor["text"], "actor.text")
    if judgment:
        require(actor["role"] in {"teacher", "student"}, "VOCAB_JUDGMENT",
                "Placement and root lessons need attributed human/teacher judgment.")
    return deepcopy(actor)


def _engagement(state, request, identity):
    engagement = _read(state, request, "engagement", identity)
    require(engagement.get("governance") == "internal", "VOCAB_AUTHORITY", "Vocabulary writes belong to an internally governed engagement.")
    require(engagement.get("status") in {"active", "ongoing", "seeded"}, "VOCAB_ENGAGEMENT", "Resume the engagement before changing its vocabulary.")
    return engagement


def _rows(value, name):
    """Accept preserved migration rows or explicit JSONL without executing data."""
    if value is None:
        return []
    if isinstance(value, str):
        value = [parse_json(line) for line in value.splitlines() if line.strip()]
    elif isinstance(value, dict) and "rows" in value:
        require(isinstance(value["rows"], list), "VOCAB_IMPORT", f"Invalid {name} rows.")
        require(all(isinstance(row, dict) and "value" in row and not row.get("uncertainty") for row in value["rows"]),
                "VOCAB_IMPORT_UNCERTAIN", f"Resolve the preserved malformed {name} row before import.")
        value = [row["value"] for row in value["rows"]]
    require(isinstance(value, list) and all(isinstance(row, dict) for row in value), "VOCAB_IMPORT", f"{name} must contain object rows.")
    return deepcopy(value)


def _families(book):
    family = {identity: [] for identity in book["roots"]}
    for identity, word in book["words"].items():
        for root in word.get("roots", []):
            if root in family:
                family[root].append(identity)
    for root, ids in family.items():
        ids.sort(key=lambda identity: _word_key(book["words"][identity]["word"]))
        # story/status/leverage are judgment or imported facts, never recomputed.
        book["roots"][root]["family"] = [book["words"][identity]["word"] for identity in ids]
    return family


def _journal(book, request, when, **facts):
    book["journal"].append({"request_id": request["request_id"], "date": _day(when),
                            "action": request["action"], "actor": _actor(request), **facts,
                            "mastery_asserted": False})


def _find_word(book, payload):
    if payload.get("word_id"):
        identity = payload["word_id"]
    else:
        fields(payload, "word")
        identity = book["word_index"].get(_word_key(payload["word"]))
    require(identity in book["words"], "VOCAB_WORD_MISSING", "Capture the word before settling it.")
    return identity, book["words"][identity]


def _capture(book, items, when):
    require(isinstance(items, list) and all(isinstance(x, dict) for x in items), "VOCAB_INBOX", "Inbox must contain note objects.")
    added, repeated, edited, word_ids = 0, 0, 0, []
    for raw in items:
        fields(raw, "word", "context", "source")
        word_key = _word_key(raw["word"])
        _text(raw["context"], "context"); _text(raw["source"], "source")
        if raw.get("noteId") is not None:
            require(type(raw["noteId"]) is int and raw["noteId"] > 0, "VOCAB_NOTE_ID", "Anki noteId must be the actual positive integer.")
            capture_id = "anki:" + str(raw["noteId"])
        elif raw.get("capture_id"):
            capture_id = "capture:" + _text(raw["capture_id"], "capture_id")
        else:
            # An identical unnumbered source row is a retry, not a new encounter.
            capture_id = "content:" + digest(raw)
        old = book["captures"].get(capture_id)
        if old:
            require(old["word_key"] == word_key, "VOCAB_CAPTURE_CONFLICT", "A capture/note identity cannot silently become another word.")
            if old["raw"] != raw:
                old.setdefault("revisions", []).append({"raw": deepcopy(old["raw"]), "date": old["date"]})
                old.update(raw=deepcopy(raw), date=when)
                edited += 1
            else:
                repeated += 1
            continue
        identity = book["word_index"].get(word_key)
        if identity is None:
            identity = _word_id(raw["word"])
            require(identity not in book["words"], "VOCAB_WORD_ID", "Generated word identity collides with preserved data.")
            book["word_index"][word_key] = identity
            book["words"][identity] = {"word_id": identity, "word": raw["word"], "context": raw["context"],
                                      "source": raw["source"], "roots": [], "status": "inbox", "encounters": 0}
        word = book["words"][identity]
        word["encounters"] += 1
        book["captures"][capture_id] = {"word_id": identity, "word_key": word_key, "date": when, "raw": deepcopy(raw)}
        word_ids.append(identity)
        added += 1
    return {"new_encounters": added, "duplicate_captures": repeated, "edited_captures": edited, "word_ids": word_ids}


def _import(state, request, p, engagement):
    identity = p["engagement_id"]
    records = engagement.get("domain_records", {})
    original = {"vocab": deepcopy(p.get("vocab", records.get("vocab.jsonl", []))),
                "roots": deepcopy(p.get("roots", records.get("roots.jsonl", []))),
                "goals": deepcopy(p["goals"]) if "goals" in p else legacy_goals(engagement),
                "inbox": deepcopy(p.get("inbox", [])), "journal_text": p.get("journal_text", "")}
    if "goals" not in p and not isinstance(engagement.get("goals", engagement.get("legacy_fields", {}).get("goals", {})), dict):
        original["goals_recovery_source"] = {"legacy_fields": deepcopy(engagement.get("legacy_fields", {})),
                                             "original_body": engagement.get("original_body"), "legacy": deepcopy(engagement.get("legacy"))}
    require(isinstance(original["goals"], dict), "VOCAB_GOALS", "Preserved goals must be an object.")
    _text(original["journal_text"], "journal_text", empty=True)
    fingerprint = digest(original)
    old = get(state, "vocabulary", identity, False)
    if old:
        _read(state, request, "vocabulary", identity)
        require(old["import_sha256"] == fingerprint, "VOCAB_IMPORT_CHANGED", "Existing vocabulary cannot be overwritten by another import; use named corrections.")
        return []
    book = {"engagement_id": identity, "words": {}, "word_index": {}, "roots": {}, "captures": {},
            "cards": {}, "journal": [], "anki_receipts": {}, "goals": original["goals"],
            "legacy_journal_text": original["journal_text"], "preserved_import": original,
            "import_sha256": fingerprint, "mastery_asserted": False}
    for row in _rows(original["vocab"], "vocab"):
        word_key = _word_key(row.get("word"))
        ident = row.get("word_id") or row.get("id") or _word_id(row["word"])
        _text(ident, "word identity")
        require(word_key not in book["word_index"] and ident not in book["words"], "VOCAB_IMPORT_DUPLICATE", "Resolve duplicate legacy words without dropping their original rows.")
        require(type(row.get("encounters", 0)) is int and row.get("encounters", 0) >= 0, "VOCAB_ENCOUNTERS", "Encounter counts must be nonnegative integers.")
        require(isinstance(row.get("roots", []), list) and all(isinstance(x, str) for x in row.get("roots", [])), "VOCAB_ROOTS", "Root links must be identifiers.")
        book["words"][ident] = {**row, "word_id": ident, "encounters": row.get("encounters", 0)}
        book["word_index"][word_key] = ident
    for row in _rows(original["roots"], "roots"):
        root = _text(row.get("root_id"), "root_id")
        require(root not in book["roots"], "VOCAB_IMPORT_DUPLICATE", "Repeated legacy root identity.")
        book["roots"][root] = row
    # Dangling old references stay visible as unresolved; do not invent a root.
    stats = _capture(book, original["inbox"], p["date"])
    _families(book)
    _journal(book, request, p["date"], imported_words=len(book["words"]), imported_roots=len(book["roots"]), **stats)
    return [put("vocabulary", identity, book)]


def plan(state, request):
    action, p = request.get("action"), request.get("payload")
    require(action in ACTIONS, "UNKNOWN_ACTION", str(action))
    fields(p, "engagement_id", "date")
    _day(p["date"]); _actor(request)
    engagement = _engagement(state, request, p["engagement_id"])
    if action == "vocabulary.import_legacy":
        return _import(state, request, p, engagement)
    book = _read(state, request, "vocabulary", p["engagement_id"])
    facts = {}
    if action == "vocabulary.inbox.import":
        fields(p, "items")
        facts = _capture(book, p["items"], p["date"])
        if not facts["new_encounters"] and not facts["edited_captures"]:
            return []
    elif action == "vocabulary.word.settle":
        _actor(request, judgment=True)
        fields(p, "placement")
        identity, word = _find_word(book, p)
        placement = p["placement"]
        fields(placement, "root_verdict", "roots")
        require(set(placement) <= PLACEMENT_FIELDS, "VOCAB_PLACEMENT", "Placement does not rewrite the captured word, first context, identity or count.")
        meaning = word_gloss(placement)
        require(bool(meaning["gloss"].strip()), "VOCAB_GLOSS", "Placement needs gloss/gloss_language or legacy gloss_zh.")
        _text(placement["root_verdict"], "root_verdict")
        roots = placement["roots"]
        require(isinstance(roots, list) and all(isinstance(x, str) for x in roots) and len(roots) == len(set(roots)), "VOCAB_ROOTS", "Use distinct root identities; an empty list is valid for a story word.")
        require(all(root in book["roots"] and root != "_meta" for root in roots), "VOCAB_ROOT_MISSING", "Decide/create the actual roots before linking the word.")
        for name in ("trap", "niche"):
            if name in placement: _text(placement[name], name, empty=True)
        was_settled = word.get("status") == "settled"
        if was_settled:
            fields(p, "reason"); _text(p["reason"], "reason")
        word.setdefault("placement_history", []).append({
            "date": p["date"], "previous": {k: deepcopy(word[k]) for k in sorted(PLACEMENT_FIELDS) if k in word},
            "previous_presence": {k: k in word for k in sorted(PLACEMENT_FIELDS)},
            "actor": _actor(request), "reason": p.get("reason")})
        # An actual attributed placement replaces the current meaning atomically.
        # Unrevised imported words and prior history retain their original shape.
        for name in ("gloss", "gloss_language", "gloss_zh"):
            word.pop(name, None)
        word.update({k: deepcopy(value) for k, value in placement.items() if k != "gloss_zh"},
                    **meaning, status="settled")
        word.setdefault("settled_at", p["date"])
        facts = {"word_ids": [identity], "settled": 0 if was_settled else 1, "revised": was_settled}
    elif action == "vocabulary.root.decide":
        _actor(request, judgment=True)
        fields(p, "root_id", "decision", "reason")
        root = _text(p["root_id"], "root_id")
        require(root != "_meta", "VOCAB_ROOT_META", "Seed metadata is not a learning root.")
        decision = p["decision"]
        require(isinstance(decision, dict) and bool(decision) and set(decision) <= {"variants", "origin", "gloss", "story", "leverage", "status"}, "VOCAB_ROOT_DECISION", "Change only root judgment fields, not its derived family or graduation evidence.")
        if "status" in decision:
            require(decision["status"] in {"dormant", "learnable"}, "VOCAB_ROOT_STATUS", "Learning status requires the explicit root lesson/graduation action.")
        for name, value in decision.items():
            if name == "variants":
                require(isinstance(value, list) and all(isinstance(x, str) and x.strip() for x in value), "VOCAB_ROOT_VARIANTS", "Root variants must be text.")
            else:
                _text(value, name, empty=name == "story")
        data = book["roots"].get(root, {"root_id": root, "status": "dormant", "family": []})
        require(not data.get("graduation") or "status" not in decision, "VOCAB_ROOT_STATUS", "Keep the recorded root lesson when revising its description.")
        data.setdefault("decision_history", []).append({"date": p["date"], "previous": {k: deepcopy(data.get(k)) for k in decision}, "reason": _text(p["reason"], "reason"), "actor": _actor(request)})
        data.update(deepcopy(decision)); book["roots"][root] = data
        facts = {"root_ids": [root], "root_decision": True}
    elif action == "vocabulary.root.graduate":
        _actor(request, judgment=True)
        fields(p, "root_id", "lesson", "examples")
        root = book["roots"].get(p["root_id"])
        require(root is not None and p["root_id"] != "_meta", "VOCAB_ROOT_MISSING", "Unknown root.")
        require(not root.get("graduation"), "VOCAB_ROOT_GRADUATED", "This root lesson is already recorded.")
        families = _families(book)
        family = [ident for ident in families[p["root_id"]] if book["words"][ident].get("status") == "settled"]
        require(len(family) >= 3, "VOCAB_ROOT_THRESHOLD", "At least three distinct settled family words make a candidate, not an automatic graduation.")
        examples = p["examples"]
        require(isinstance(examples, list) and all(isinstance(x, str) for x in examples) and len(set(examples)) >= 2 and set(examples) <= set(family), "VOCAB_ROOT_EXAMPLES", "The root card needs at least two actual settled family word IDs.")
        _text(p["lesson"], "actual root lesson"); _text(root.get("story"), "root story"); _text(root.get("gloss"), "root meaning")
        graduation = {"date": p["date"], "lesson": p["lesson"], "examples": deepcopy(examples), "family_word_ids": family, "actor": _actor(request), "mastery_asserted": False}
        root.update(status="learning", graduation=graduation)
        card_id = "ROOT-" + digest([p["engagement_id"], p["root_id"]])[:24]
        book["cards"][card_id] = {"card_id": card_id, "root_id": p["root_id"], "model": "RootCard", "Root": p["root_id"], "Meaning": root["gloss"], "Examples": "; ".join(book["words"][ident]["word"] for ident in examples), "lesson": p["lesson"], "source_word_ids": examples, "anki_status": "not_sent", "mastery_asserted": False}
        facts = {"root_ids": [p["root_id"]], "graduated": 1, "card_ids": [card_id]}
    elif action == "vocabulary.anki.record":
        fields(p, "operation_id", "note", "note_id")
        _validate_note(p["note"])
        require(type(p["note_id"]) is int and p["note_id"] > 0, "VOCAB_ANKI_RECEIPT", "Record an actual successful Anki note ID, not a planned send.")
        receipt = {"note": deepcopy(p["note"]), "note_id": p["note_id"], "actor": _actor(request), "date": p["date"]}
        if p.get("card_id"):
            require(p["card_id"] in book["cards"], "VOCAB_CARD", "Unknown root card.")
            card = book["cards"][p["card_id"]]
            require(p["note"] == root_card_note(card, p["note"]["deckName"]), "VOCAB_CARD_CHANGED", "The receipt must bind the actual root card note.")
            receipt["card_id"] = p["card_id"]
        existing = book["anki_receipts"].get(p["operation_id"])
        if existing:
            require(existing == receipt, "VOCAB_ANKI_CONFLICT", "An operation identity already binds another receipt.")
            return []
        book["anki_receipts"][p["operation_id"]] = receipt
        if p.get("card_id"):
            book["cards"][p["card_id"]].update(anki_status="sent", anki_note_id=p["note_id"])
        facts = {"anki_operation_id": p["operation_id"], "anki_note_id": p["note_id"]}
    _families(book)
    _journal(book, request, p["date"], **facts)
    return [put("vocabulary", p["engagement_id"], book)]


def summary(state, engagement_id, query="", as_of=None):
    book = get(state, "vocabulary", engagement_id)
    families = _families(book)
    q = query.casefold().strip()
    matches = [deepcopy(word) for word in book["words"].values() if not q or q in json.dumps(word, ensure_ascii=False).casefold()]
    candidates, dangling = [], []
    for root, ids in families.items():
        if root != "_meta" and sum(book["words"][ident].get("status") == "settled" for ident in ids) >= 3 and not book["roots"][root].get("graduation"):
            candidates.append(root)
    for ident, word in book["words"].items():
        dangling += [{"word_id": ident, "root_id": root} for root in word.get("roots", []) if root not in book["roots"]]
    as_of = _day(as_of or max(event["date"] for event in book["journal"]))
    cutoff = (date.fromisoformat(as_of) - timedelta(days=6)).isoformat()
    dates, missing_dates = [], 0
    for word in book["words"].values():
        if word.get("status") != "settled": continue
        try: day = _day(word.get("settled_at"))
        except DomainError:
            missing_dates += 1
            continue
        if day <= as_of: dates.append(day)
    cumulative, total = [], 0
    for day in sorted(set(dates)):
        total += dates.count(day)
        cumulative.append({"date": day, "settled": total})
    progress = {"words_settled_year": sum(day[:4] == as_of[:4] for day in dates),
                "weekly_settle_min": sum(cutoff <= day <= as_of for day in dates),
                "roots_graduated_year": sum(bool(root.get("graduation")) and root["graduation"]["date"][:4] == as_of[:4] and root["graduation"]["date"] <= as_of for root in book["roots"].values())}
    return {"engagement_id": engagement_id, "goals": deepcopy(book["goals"]), "word_count": len(book["words"]),
            "settled_count": sum(w.get("status") == "settled" for w in book["words"].values()),
            "root_lesson_count": sum(bool(r.get("graduation")) for r in book["roots"].values()),
            "legacy_learning_roots": [i for i, r in book["roots"].items() if r.get("status") == "learning" and not r.get("graduation")],
            "graduation_candidates": candidates, "unresolved_root_refs": dangling,
            "words": matches, "roots": deepcopy(book["roots"]), "cards": deepcopy(book["cards"]),
            "journal": deepcopy(book["journal"]), "legacy_journal_text": book["legacy_journal_text"], "mastery_asserted": False,
            "statistics_as_of": as_of, "week_definition": "inclusive trailing seven calendar days", "goal_progress": progress,
            "cumulative_settled": cumulative, "settled_with_unknown_date": missing_dates,
            "scheduling_authority": "Anki/FSRS outside this vocabulary"}


def export_data(state, engagement_id):
    book = get(state, "vocabulary", engagement_id); _families(book)
    jsonl = lambda rows: "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows)
    lines = [book["legacy_journal_text"].rstrip(), "", "## Current vocabulary events", ""]
    for entry in book["journal"]:
        facts = {k: v for k, v in entry.items() if k not in {"actor", "date", "action"}}
        lines.append(f"- {entry['date']} {entry['action']} — {json.dumps(facts, ensure_ascii=False)}")
    return {"vocab.jsonl": jsonl(book["words"].values()), "roots.jsonl": jsonl(book["roots"].values()),
            "root_cards.json": json.dumps(list(book["cards"].values()), ensure_ascii=False, indent=2),
            "vocab_journal.md": "\n".join(lines) + "\n", "goals.json": json.dumps(book["goals"], ensure_ascii=False, indent=2)}


_VIEW_TEXT = {
    "zh": {
        "title": "词汇库", "intro": "私有只读视图。安放与词根决定在 T2AG 记录；复习调度由 Anki 负责，卡片不代表掌握。",
        "cumulative": "累计安放", "search": "搜索单词、词根、出处与安放说明", "roots": "词根",
        "cards": "已生成根卡", "journal": "本地操作日志", "capture": "手动采集到 Anki 收件箱",
        "capture_help": "点击才向本机 AnkiConnect 写入一个 Inbox 笔记；不改变本页主库。随后在 T2AG 拉取和安放。",
        "word": "单词", "context": "原句", "source": "出处", "submit": "添加到 Anki Inbox",
        "stats": "{words} 个词 · {settled} 已安放 · {lessons} 次有记录的根课 · 候选词根 {candidates}",
        "none": "无", "dates": "统计截至 {date}；本周口径为最近七个自然日；未知安放日期 {unknown} 个。",
        "goals": {"words_settled_year": "年内安放", "weekly_settle_min": "最近七日安放", "roots_graduated_year": "年内实际根课"},
        "no_target": "未设目标", "curve_aria": "累计安放曲线", "no_curve": "暂无有日期的安放记录。",
        "encounters": "遇见 {count} 次", "matches": "{words} 个匹配单词 · {roots} 个匹配词根", "no_matches": "没有匹配的单词或词根。",
        "statuses": {"inbox": "收件箱", "settled": "已安放", "dormant": "休眠", "learnable": "可学习", "learning": "学习中", "not_sent": "未发送", "sent": "已发送"},
        "sending": "正在提交一次请求…", "missing_note": "未收到笔记 ID",
        "success": "已加入 Anki，noteId={id}。请在 T2AG 拉取；本地库尚未改变。",
        "failure": "未确认成功：{error}。结果可能未知，先检查 Anki Inbox，勿自动重试。",
    },
    "en": {
        "title": "Vocabulary", "intro": "Private read-only view. Placements and root decisions are recorded in T2AG; Anki schedules reviews. A card does not establish mastery.",
        "cumulative": "Cumulative placements", "search": "Search words, roots, sources and placement notes", "roots": "Roots",
        "cards": "Generated root cards", "journal": "Local activity journal", "capture": "Capture to the Anki inbox manually",
        "capture_help": "Submitting writes one Inbox note through AnkiConnect on this computer. The vocabulary here stays unchanged; then import and settle the word in T2AG.",
        "word": "Word", "context": "Original sentence", "source": "Source", "submit": "Add to Anki Inbox",
        "stats": "{words} words · {settled} settled · {lessons} recorded root lessons · Candidate roots: {candidates}",
        "none": "None", "dates": "Statistics as of {date}; the weekly window is the last seven calendar days. Placements with unknown dates: {unknown}.",
        "goals": {"words_settled_year": "Settled this year", "weekly_settle_min": "Settled in the last seven days", "roots_graduated_year": "Recorded root lessons this year"},
        "no_target": "No target set", "curve_aria": "Cumulative placement chart", "no_curve": "No dated placements yet.",
        "encounters": "Encounters: {count}", "matches": "Matching words: {words} · Matching roots: {roots}", "no_matches": "No matching words or roots.",
        "statuses": {"inbox": "Inbox", "settled": "Settled", "dormant": "Dormant", "learnable": "Ready to learn", "learning": "Learning", "not_sent": "Not sent", "sent": "Sent"},
        "sending": "Submitting one request…", "missing_note": "No note ID was received",
        "success": "Added to Anki, noteId={id}. Import it in T2AG; the local vocabulary is unchanged.",
        "failure": "Success was not confirmed: {error}. The outcome may be unknown; check Anki Inbox before trying again.",
    },
}


def _script_json(value):
    return json.dumps(value, ensure_ascii=False).replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def render_html(state, engagement_id, as_of=None, *, language=None, decks=None):
    """Standalone private view. Localize UI, retaining all original user text."""
    display_language = resolve_language(state, language)["language"]
    labels = _VIEW_TEXT[display_language]
    label = lambda key: html.escape(labels[key])
    data = summary(state, engagement_id, as_of=as_of)
    inbox_deck = (DEFAULT_DECKS if decks is None else decks).inbox
    # Only this presentation copy gains the unified pair. Machine exports and
    # summary words remain exactly in their recorded shape.
    for word in data["words"]:
        meaning = word_gloss(word)
        word.pop("gloss_zh", None)
        word.update(meaning)
    return f'''<!doctype html><html lang="{display_language}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>T2AG {label("title")}</title><style>body{{font:16px system-ui;max-width:1000px;margin:2rem auto;padding:0 1rem;background:#faf9f5;color:#252525}}input,textarea,button{{font:inherit;padding:.5rem;margin:.3rem}}article{{background:white;border:1px solid #ddd;padding:1rem;margin:1rem 0}}pre{{white-space:pre-wrap}}label{{display:block}}.muted{{color:#666}}</style>
<h1>{label("title")}</h1><p class="muted">{label("intro")}</p>
<p id="stats"></p><div id="goals"></div><h2>{label("cumulative")}</h2><div id="curve"></div><label>{label("search")} <input id="query" type="search" aria-label="{label("search")}"></label><p id="search-result" role="status"></p><div id="words"></div>
<h2>{label("roots")}</h2><div id="roots"></div><h2>{label("cards")}</h2><div id="cards"></div><h2>{label("journal")}</h2><div id="journal"></div>
<h2>{label("capture")}</h2><p>{label("capture_help")}</p>
<form id="capture"><label>{label("word")} <input id="word" required></label><label>{label("context")} <textarea id="context" required></textarea></label><label>{label("source")} <input id="source" required></label><button type="submit">{label("submit")}</button><p id="result" role="status"></p></form>
<script id="vocab-data" type="application/json">{_script_json(data)}</script><script id="vocab-ui" type="application/json">{_script_json(labels)}</script>
<script id="vocab-inbox-deck" type="application/json">{_script_json(inbox_deck)}</script>''' + r'''<script>
const data=JSON.parse(document.getElementById('vocab-data').textContent),ui=JSON.parse(document.getElementById('vocab-ui').textContent);
const inboxDeck=JSON.parse(document.getElementById('vocab-inbox-deck').textContent);
const el=id=>document.getElementById(id);const block=(parent,text)=>{const node=document.createElement('pre');node.textContent=text;parent.appendChild(node)};
const message=(key,values)=>ui[key].replace(/\{(\w+)\}/g,(_,name)=>String(values[name]));
const status=value=>ui.statuses[value]??value??'';
el('stats').textContent=message('stats',{words:data.word_count,settled:data.settled_count,lessons:data.root_lesson_count,candidates:data.graduation_candidates.join(', ')||ui.none});
block(el('goals'),message('dates',{date:data.statistics_as_of,unknown:data.settled_with_unknown_date}));
for(const [key,label] of Object.entries(ui.goals)){const count=data.goal_progress[key],target=data.goals[key];const p=document.createElement('p');p.textContent=label+' '+count+' / '+(target??ui.no_target);if(Number.isFinite(target)&&target>0){const meter=document.createElement('progress');meter.max=target;meter.value=count;meter.setAttribute('aria-label',label);p.appendChild(meter)}el('goals').appendChild(p)}
if(data.cumulative_settled.length){const ns='http://www.w3.org/2000/svg';const svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 600 120');svg.setAttribute('role','img');svg.setAttribute('aria-label',ui.curve_aria);const line=document.createElementNS(ns,'polyline');const rows=data.cumulative_settled,max=rows[rows.length-1].settled;line.setAttribute('points',rows.map((r,i)=>(10+i*580/Math.max(1,rows.length-1))+','+(110-r.settled*100/max)).join(' '));line.setAttribute('fill','none');line.setAttribute('stroke','#246956');line.setAttribute('stroke-width','3');svg.appendChild(line);el('curve').appendChild(svg);block(el('curve'),rows.map(r=>r.date+': '+r.settled).join(' · '))}else block(el('curve'),ui.no_curve);
function render(){const q=el('query').value.toLocaleLowerCase();let words=0,roots=0;el('words').replaceChildren();for(const w of data.words){if(!JSON.stringify(w).toLocaleLowerCase().includes(q))continue;words++;const a=document.createElement('article');const h=document.createElement('h3');h.textContent=w.word+' · '+status(w.status)+' · '+message('encounters',{count:w.encounters});a.appendChild(h);if(w.gloss){const meaning=document.createElement('p');meaning.textContent=w.gloss;meaning.lang=w.gloss_language;a.appendChild(meaning)}block(a,[w.context,w.source,w.root_verdict,w.trap,w.niche].filter(Boolean).join('\n'));el('words').appendChild(a)}el('roots').replaceChildren();for(const [id,r] of Object.entries(data.roots)){if(id==='_meta'||(q&&!JSON.stringify(r).toLocaleLowerCase().includes(q)))continue;roots++;block(el('roots'),[id,r.gloss,r.story,status(r.status),(r.family||[]).join(', ')].filter(Boolean).join(' · '))}el('search-result').textContent=words||roots?message('matches',{words,roots}):ui.no_matches}el('query').addEventListener('input',render);render();
for(const card of Object.values(data.cards))block(el('cards'),[card.Root,card.Meaning,card.Examples,status(card.anki_status)].join(' · '));
if(data.legacy_journal_text)block(el('journal'),data.legacy_journal_text);for(const row of data.journal)block(el('journal'),row.date+' '+row.action+' '+JSON.stringify(row));
const esc=s=>s.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
el('capture').addEventListener('submit',async event=>{
  event.preventDefault();const button=event.submitter;button.disabled=true;el('result').textContent=ui.sending;
  const note={deckName:inboxDeck,modelName:'VocabInbox',fields:{Word:esc(el('word').value),Context:esc(el('context').value),Source:esc(el('source').value)},options:{allowDuplicate:false}};
  try{
    const response=await fetch('http://127.0.0.1:8765',{method:'POST',body:JSON.stringify({action:'addNote',version:6,params:{note}})});
    const result=await response.json();if(result.error||!Number.isSafeInteger(result.result)||result.result<=0)throw Error(result.error||ui.missing_note);
    el('result').textContent=message('success',{id:result.result});
  }catch(error){el('result').textContent=message('failure',{error:error.message})}
  finally{button.disabled=false}
});
</script></html>'''


def inbox_note(word, context, source, deck=DEFAULT_DECKS.inbox):
    return {"deckName": _text(deck, "deck"), "modelName": "VocabInbox",
            "fields": {"Word": html.escape(_text(word, "word")), "Context": html.escape(_text(context, "context")), "Source": html.escape(_text(source, "source"))},
            "options": {"allowDuplicate": False}}


def root_card_note(card, deck=DEFAULT_DECKS.roots):
    return {"deckName": _text(deck, "deck"), "modelName": "RootCard",
            "fields": {name: html.escape(_text(card[name], name)) for name in ("Root", "Meaning", "Examples")},
            "options": {"allowDuplicate": False}}


def _validate_note(note):
    require(isinstance(note, dict) and set(note) == {"deckName", "modelName", "fields", "options"}, "VOCAB_ANKI_NOTE", "Use the prepared note shape.")
    _text(note["deckName"], "deckName")
    names = {"VocabInbox": {"Word", "Context", "Source"}, "RootCard": {"Root", "Meaning", "Examples"}}
    require(note["modelName"] in names and isinstance(note["fields"], dict) and set(note["fields"]) == names[note["modelName"]], "VOCAB_ANKI_NOTE", "Unknown vocabulary model or fields.")
    require(note["options"] == {"allowDuplicate": False}, "VOCAB_ANKI_NOTE", "Do not automatically permit duplicate notes.")
    for value in note["fields"].values():
        _text(value, "note field")
        require("<" not in value and ">" not in value, "VOCAB_ANKI_HTML", "Escape plain vocabulary content before placing it in Anki HTML fields.")


def _anki_transport(action, params):
    request = Request("http://127.0.0.1:8765", data=json.dumps({"action": action, "version": 6, "params": params}).encode(), headers={"Content-Type": "application/json"}, method="POST")
    with urlopen(request, timeout=10) as response:
        raw = response.read(8_000_001)
    require(len(raw) <= 8_000_000, "VOCAB_ANKI_RESPONSE", "Anki response is unexpectedly large.")
    return parse_json(raw)


def _anki_call(transport, action, params):
    response = transport(action, params)
    require(isinstance(response, dict) and set(response) == {"result", "error"}, "VOCAB_ANKI_RESPONSE", "Unexpected AnkiConnect response.")
    require(response["error"] is None, "VOCAB_ANKI_ERROR", str(response["error"]))
    return response["result"]


def _anki_text(value):
    """Anki fields are HTML; retain raw fields separately and decode text once."""
    class PlainText(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.parts = []
            self.hidden = 0

        def handle_starttag(self, tag, attrs):
            if tag in {"script", "style"}: self.hidden += 1
            elif not self.hidden and tag in {"br", "p", "div", "li", "tr"}: self.parts.append("\n")

        def handle_endtag(self, tag):
            if tag in {"script", "style"}: self.hidden = max(0, self.hidden - 1)
            elif not self.hidden and tag in {"p", "div", "li", "tr"}: self.parts.append("\n")

        def handle_data(self, data):
            if not self.hidden: self.parts.append(data)

    parser = PlainText()
    parser.feed(value); parser.close()
    return "".join(parser.parts).strip()


def anki_read_inbox(transport=None, deck=DEFAULT_DECKS.inbox):
    """Explicit read command only. No deletion, tagging, settle or scheduling."""
    _text(deck, "deck")
    require('"' not in deck and "\\" not in deck, "VOCAB_ANKI_DECK", "Use a literal deck name.")
    call = transport or _anki_transport
    ids = _anki_call(call, "findNotes", {"query": f'deck:"{deck}"'})
    require(isinstance(ids, list) and all(type(x) is int and x > 0 for x in ids), "VOCAB_ANKI_RESPONSE", "Anki must return actual note IDs.")
    if not ids: return []
    notes = _anki_call(call, "notesInfo", {"notes": ids})
    require(isinstance(notes, list), "VOCAB_ANKI_RESPONSE", "Anki notesInfo must return a list.")
    items = []
    for note in notes:
        require(isinstance(note, dict) and note.get("noteId") in ids and isinstance(note.get("fields"), dict), "VOCAB_ANKI_RESPONSE", "Unexpected inbox note.")
        row = {"noteId": note["noteId"], "anki_raw_fields": {}}
        for field, name in (("Word", "word"), ("Context", "context"), ("Source", "source")):
            data = note["fields"].get(field)
            require(isinstance(data, dict) and isinstance(data.get("value"), str), "VOCAB_ANKI_FIELDS", f"Missing {field} in the Inbox note.")
            row["anki_raw_fields"][field] = data["value"]
            row[name] = _anki_text(data["value"])
        items.append(row)
    require(len(items) == len(ids) and {x["noteId"] for x in items} == set(ids), "VOCAB_ANKI_RESPONSE", "Incomplete or duplicate notesInfo response.")
    return items


def anki_write_note(note, transport=None):
    """Explicit write command. Do not retry an unknown result automatically."""
    _validate_note(note)
    ident = _anki_call(transport or _anki_transport, "addNote", {"note": deepcopy(note)})
    require(type(ident) is int and ident > 0, "VOCAB_ANKI_RESPONSE", "Anki did not acknowledge an actual note ID.")
    return {"note_id": ident, "note": deepcopy(note), "mastery_asserted": False}


DOMAIN_DECLARATION = {
    "order": 11,
    "kinds": ENTITY_KINDS,
    "checks": {
        "domain_references": ENTITY_KINDS,
    },
}
