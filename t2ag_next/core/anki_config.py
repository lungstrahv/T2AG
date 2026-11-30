"""Local vocabulary deck preferences and verified legacy default extraction."""

import ast
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from t2ag_next.core.instance_layout import _plain
from t2ag_next.core.model import DomainError, parse_json, require


@dataclass(frozen=True)
class DeckConfig:
    inbox: str
    roots: str


DEFAULT_DECKS = DeckConfig("T2AG Inbox", "T2AG Roots")
CONFIG_NAME = "anki-decks.json"


def parse_deck_config(data):
    require(
        isinstance(data, dict) and set(data) == {"schema_version", "inbox", "roots"}
        and type(data["schema_version"]) is int and data["schema_version"] == 1,
        "ANKI_DECK_CONFIG_INVALID", "Expected version 1 of the local Anki deck configuration.",
    )
    for name in ("inbox", "roots"):
        deck = data[name]
        require(
            isinstance(deck, str) and bool(deck.strip())
            and all(character not in deck for character in ('"', "\\", "\x00", "\r", "\n")),
            "ANKI_DECK_CONFIG_INVALID", "Set literal nonempty Inbox and Roots deck names.",
        )
    return DeckConfig(data["inbox"], data["roots"])


def read_deck_config(instance_root, *, required=True):
    """Read the logical instance root without initializing or updating it."""
    path = _plain(Path(instance_root).absolute() / CONFIG_NAME)
    try:
        raw = path.read_bytes()
    except FileNotFoundError as exc:
        if not required:
            return None
        raise DomainError(
            "ANKI_DECK_CONFIG_REQUIRED",
            "Use an explicit deck or preserve this instance's verified Anki deck configuration.",
        ) from exc
    except OSError as exc:
        raise DomainError("ANKI_DECK_CONFIG_IO", "Could not read the local Anki deck configuration.") from exc
    try:
        data = parse_json(raw)
    except DomainError as exc:
        raise DomainError("ANKI_DECK_CONFIG_INVALID", "Invalid local Anki deck configuration JSON.") from exc
    return parse_deck_config(data)


def write_deck_config_if_absent(instance_root, decks):
    """Publish validated bytes once; preserve an existing valid configuration."""
    require(isinstance(decks, DeckConfig), "ANKI_DECK_CONFIG_INVALID", "Expected validated Anki deck preferences.")
    data = {"schema_version": 1, **asdict(decks)}
    parse_deck_config(data)
    path = _plain(Path(instance_root).absolute() / CONFIG_NAME)
    if read_deck_config(path.parent, required=False) is not None:
        return False
    temporary = None
    try:
        with NamedTemporaryFile(mode="wb", prefix=".anki-decks-", dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        try:
            # Windows rename refuses an existing destination. On POSIX, link
            # provides the same atomic no-replace publication.
            if os.name == "nt":
                temporary.rename(path)
            else:
                os.link(temporary, path)
        except FileExistsError:
            read_deck_config(path.parent)
            return False
        return True
    except OSError as exc:
        raise DomainError("ANKI_DECK_CONFIG_IO", "Could not safely save the local Anki deck configuration.") from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _function(tree, name):
    return next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)


def _deck_default(tree, name):
    args = _function(tree, name).args
    positional = args.posonlyargs + args.args
    defaults = zip(positional[len(positional) - len(args.defaults):], args.defaults)
    return next(ast.literal_eval(value) for arg, value in defaults if arg.arg == "deck")


def _legacy_defaults(cli, vocabulary):
    cli_tree = ast.parse(cli.read_bytes())
    tree = ast.parse(vocabulary.read_bytes())
    options = [
        call for call in ast.walk(cli_tree)
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
        and call.func.attr == "add_argument" and call.args
        and isinstance(call.args[0], ast.Constant) and call.args[0].value == "--deck"
    ]
    option, = options
    cli_inbox = next(ast.literal_eval(arg.value) for arg in option.keywords if arg.arg == "default")
    browser_inbox, = [
        match.group(1)
        for node in ast.walk(_function(tree, "render_html"))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        for match in re.finditer(r"""deckName:\s*['"]([^'"]+)['"]""", node.value)
    ]
    if not cli_inbox == browser_inbox == _deck_default(tree, "inbox_note") == _deck_default(tree, "anki_read_inbox"):
        raise ValueError("Legacy Inbox defaults disagree.")
    return parse_deck_config({"schema_version": 1, "inbox": cli_inbox, "roots": _deck_default(tree, "root_card_note")})


def legacy_deck_config(runtime_root, instance_root):
    """Read saved preferences, or infer agreeing literal defaults from a verified old runtime."""
    saved = read_deck_config(instance_root, required=False)
    if saved is not None:
        return saved
    package = Path(runtime_root).absolute() / "t2ag_next"
    nested = _plain(package / "domains" / "student" / "vocabulary.py")
    vocabulary = nested if nested.is_file() else _plain(package / "vocabulary.py")
    try:
        return _legacy_defaults(_plain(package / "cli.py"), vocabulary)
    except (OSError, StopIteration, SyntaxError, ValueError, TypeError, DomainError) as exc:
        raise DomainError(
            "ANKI_LEGACY_DECK_CONFIG_UNKNOWN",
            "Verify the existing Inbox and Roots deck names before publishing the upgraded runtime.",
        ) from exc
