"""Static local module discovery for opt-in developer test planning."""
from __future__ import annotations

import ast
import hashlib
from importlib.util import resolve_name
from keyword import iskeyword
from pathlib import PurePosixPath
import re


TEST_MODULE = re.compile(r'(?:[A-Za-z_][A-Za-z0-9_]*\.)*test_[A-Za-z0-9_]+')


def module_name(path):
    """Return the name as imported from the source root or the tests cwd."""
    relative = PurePosixPath(path)
    if relative.suffix != '.py' or relative.parts[0] not in {'t2ag_next', 'tests'}:
        return None
    parts = relative.with_suffix('').parts
    if parts[0] == 'tests':
        parts = parts[1:]
    if parts[-1] == '__init__':
        parts = parts[:-1]
    if parts and all(part.isidentifier() and not iskeyword(part) and part != '__pycache__' for part in parts):
        return '.'.join(parts)
    return None


def discover(root):
    """Discover in-root Python sources that can participate in local imports."""
    return sorted(
        name for area in ('t2ag_next', 'tests')
        for path in (root / area).rglob('*.py')
        if path.is_file() and path.resolve().is_relative_to(root)
        if module_name(name := path.relative_to(root).as_posix()) is not None
    )


def runnable_tests(paths):
    inventory = set(paths)
    tests = {}
    for path in paths:
        relative = PurePosixPath(path)
        if relative.parts[0] != 'tests' or relative.name == '__init__.py':
            continue
        name = module_name(path)
        if name is None or not TEST_MODULE.fullmatch(name):
            continue
        packages = relative.parts[1:-1]
        if all('/'.join(('tests', *packages[:depth], '__init__.py')) in inventory
               for depth in range(1, len(packages) + 1)):
            tests[name] = path
    return tests


def shared_module(name):
    if name is None:
        return False
    central = {'t2ag_next', 't2ag_next.model', 't2ag_next.journal', 't2ag_next.cli',
               't2ag_next.action_registry', 't2ag_next.service', 't2ag_next.core'}
    return name in central or name.startswith(('t2ag_next.core.', 't2ag_next.service.'))


def _dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute) and (parent := _dotted(node.value)):
        return f'{parent}.{node.attr}'
    return None


def _literal(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _dependencies(tree, name, is_package, known):
    dependencies = set()
    aliases = {}
    dynamic = set()

    def include(target):
        while target:
            if target in known:
                dependencies.add(target)
            target = target.rpartition('.')[0]

    def remember(alias, target):
        aliases.setdefault(alias, set()).add(target)

    include(name)  # Importing a submodule also runs each real parent initializer.
    package = name if is_package else name.rpartition('.')[0]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for item in node.names:
                include(item.name)
                base = item.name.split('.')[0]
                remember(item.asname or base, item.name if item.asname else base)
        elif isinstance(node, ast.ImportFrom):
            target = node.module or ''
            if node.level:
                try:
                    target = resolve_name('.' * node.level + target, package)
                except ImportError:
                    dynamic.add((node.lineno, 'unresolved relative import'))
                    continue
            include(target)
            for item in node.names:
                if item.name != '*':
                    member = f'{target}.{item.name}'
                    if member in known:
                        include(member)
                    remember(item.asname or item.name, member)

    def qualified(node, *, imported=False):
        name = _dotted(node)
        if name is None:
            return set()
        head, _, tail = name.partition('.')
        defaults = set() if imported else {head}
        return {f'{target}.{tail}' if tail else target for target in aliases.get(head, defaults)}

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        targets = qualified(node.func)
        if targets & {'unittest.mock.patch', 'unittest.mock.patch.multiple'}:
            argument = node.args[0] if node.args else next(
                (keyword.value for keyword in node.keywords if keyword.arg == 'target'), None)
            if literal := _literal(argument):
                include(literal)
            elif targets & {'unittest.mock.patch.multiple'} and (resolved := qualified(argument, imported=True)):
                for target in resolved:
                    include(target)
            else:
                dynamic.add((node.lineno, 'dynamic patch target'))
        if 'unittest.mock.patch.object' in targets:
            argument = node.args[0] if node.args else next(
                (keyword.value for keyword in node.keywords if keyword.arg == 'target'), None)
            resolved = qualified(argument, imported=True)
            if resolved:
                for target in resolved:
                    include(target)
            else:
                dynamic.add((node.lineno, 'dynamic patch.object target'))
        if targets & {'importlib.import_module', 'builtins.__import__', '__import__'}:
            literal = _literal(node.args[0]) if node.args else None
            if literal and not literal.startswith('.'):
                include(literal)
            else:
                dynamic.add((node.lineno, 'dynamic import target'))
    return dependencies - {name}, sorted(dynamic)


def scan(root, paths, changed):
    """Use the same bytes for static edges and the plan's source hashes."""
    known = {module_name(path) for path in [*paths, *changed]} - {None}
    edges = {name: set() for name in known}
    fingerprints = {}
    review = []
    for path in paths:
        name = module_name(path)
        raw = (root / path).read_bytes()
        fingerprints[path] = hashlib.sha256(raw).hexdigest()
        try:
            tree = ast.parse(raw, filename=path)
        except (SyntaxError, ValueError):
            review.append(f'{path}: Python source could not be parsed')
            continue
        dependencies, dynamic = _dependencies(tree, name, path.endswith('/__init__.py'), known)
        edges[name].update(dependencies)
        review.extend(f'{path}:{line}: {reason}' for line, reason in dynamic)
    return edges, fingerprints, review


def dependents(edges, changed):
    affected = set(changed)
    while True:
        added = {name for name, imports in edges.items() if imports & affected} - affected
        if not added:
            return affected
        affected.update(added)
