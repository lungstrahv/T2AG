"""Discover runtime modules and combine domain-owned declarations."""
import ast
from functools import lru_cache
from importlib import import_module
from keyword import iskeyword
from pathlib import Path

from . import PACKAGE_ROOT
from .core.model import require


# Check order is part of the plan/diagnostic wire contract. Domain modules
# contribute trigger and read memberships. Projection has no trigger kinds.
CHECK_ORDER = (
    "routes", "references", "groups", "teaching", "learning_history",
    "domain_references", "authorization", "exchange", "cloud", "lifecycles",
    "exam_inventory", "projection", "issues",
)


def runtime_paths(package_root: Path) -> set[str]:
    """Inventory Python sources in regular packages, relative to the install root."""
    root = package_root.resolve()
    paths = set()
    for path in root.rglob("*.py"):
        relative = path.relative_to(root)
        if "__pycache__" in relative.parts or not path.is_file():
            continue
        if not all(part.isidentifier() and not iskeyword(part)
                   for part in (*relative.parts[:-1], path.stem)):
            continue
        parents = tuple(relative.parents)[:-1]
        if all((root / parent / "__init__.py").is_file() for parent in parents):
            paths.add((Path(root.name) / relative).as_posix())
    return paths


def _literal_entity_writes(tree):
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
        index = {"put": 0, "_new": 1}.get(function)
        if index is not None and len(node.args) > index:
            argument = node.args[index]
            if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
                yield argument.value


def _declarations(package_root):
    modules, literal_writes = [], {}
    for name in sorted(runtime_paths(package_root)):
        if not name.startswith("t2ag_next/domains/"):
            continue
        relative = Path(name).relative_to("t2ag_next")
        path = package_root / relative
        tree = ast.parse(path.read_bytes(), filename=name)
        assignments = {
            target.id
            for node in tree.body if isinstance(node, (ast.Assign, ast.AnnAssign))
            for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
            if isinstance(target, ast.Name)
        }
        declares = "DOMAIN_DECLARATION" in assignments
        has_actions = "ACTIONS" in assignments
        require(not has_actions or declares, "DOMAIN_DECLARATION", f"Action owner needs a declaration: {name}")
        for kind in _literal_entity_writes(tree):
            literal_writes.setdefault(kind, name)
        if declares:
            parts = relative.with_suffix("").parts
            module = ".".join(("t2ag_next", *(parts[:-1] if parts[-1] == "__init__" else parts)))
            modules.append(import_module(module))
    return modules, literal_writes


def collect(modules):
    """Combine ownership and check inputs, rejecting ambiguous declarations."""
    ordered, action_owners, kind_owners = {}, {}, {}
    inputs = {check: set() for check in CHECK_ORDER}
    reads = {}
    for module in modules:
        record = module.DOMAIN_DECLARATION
        kinds = set(record["kinds"])
        owner = module.__name__
        actions = getattr(module, "ACTIONS", ())
        if "order" in record or actions:
            order = record.get("order")
            require(type(order) is int and order >= 0 and order not in ordered
                    and bool(actions) and callable(getattr(module, "plan", None)),
                    "DOMAIN_DECLARATION", f"Missing, invalid or duplicate action owner order: {owner}")
            ordered[order] = module
        for action in actions:
            require(action not in action_owners, "DUPLICATE_ACTION", "Domain action ownership overlaps.")
            action_owners[action] = module
        for kind in kinds:
            require(kind not in kind_owners, "DUPLICATE_KIND", f"Entity kind has more than one owner: {kind}")
            kind_owners[kind] = module
        for check, triggers in record.get("checks", {}).items():
            require(check in inputs and set(triggers) <= kinds,
                    "DOMAIN_DECLARATION", f"Unknown check or unowned trigger in {owner}: {check}")
            inputs[check].update(triggers)
        for check, projections in record.get("check_reads", {}).items():
            require(check in inputs and set(projections) <= kinds and set(projections.values()) == {"entity"},
                    "DOMAIN_DECLARATION", f"Unknown check or unowned read in {owner}: {check}")
            reads.setdefault(check, {}).update(projections)
    require(all(members or check == "projection" for check, members in inputs.items()),
            "DOMAIN_DECLARATION", "Every affected check family needs a domain trigger.")
    return tuple(ordered[order] for order in sorted(ordered)), action_owners, kind_owners, inputs, reads


@lru_cache(maxsize=1)
def domain_registry():
    modules, literal_writes = _declarations(PACKAGE_ROOT)
    registry = collect(modules)
    for kind, source in literal_writes.items():
        require(kind in registry[2], "DOMAIN_DECLARATION", f"No owner for entity {kind}: {source}")
    return registry


def actions():
    from .domains.governance.contract import LEGACY_ACTIONS
    return sorted(domain_registry()[1].keys() - LEGACY_ACTIONS)


def has_implementation(reference):
    """Validate the stable action/check vocabulary without importing services."""
    if not isinstance(reference, str):
        return False
    from .domains.governance.contract import LEGACY_ACTIONS, RETIRED_CHECK_FAMILIES
    category, _, name = reference.partition(":")
    _, action_owners, _, check_inputs, _ = domain_registry()
    if category == "action":
        return name in action_owners and name not in LEGACY_ACTIONS
    return category == "check" and name in check_inputs and name not in RETIRED_CHECK_FAMILIES
