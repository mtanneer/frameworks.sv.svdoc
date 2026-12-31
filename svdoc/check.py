"""svdoc check: list everything that has no doc comment."""

from .ir import ClassDoc, InterfaceDoc, ModuleDoc, PackageDoc
from .parser import _parse_all

# ``--fix`` scaffolds are placeholders, not documentation
_PLACEHOLDERS = ("", "TODO", "@brief TODO")


def documented(doc: str | None) -> bool:
    return doc is not None and doc.strip() not in _PLACEHOLDERS


def _subroutines(subs, scope):
    for s in subs:
        yield s.kind, f"{scope}.{s.name}", s.doc
        for a in s.args:
            yield "argument", f"{scope}.{s.name}.{a.name}", a.doc


def _items(doc, scope=""):
    """``(kind, dotted name, doc)`` for a construct and everything inside it."""
    name = f"{scope}{doc.name}"
    kind = {ModuleDoc: "module", InterfaceDoc: "interface", PackageDoc: "package", ClassDoc: "class"}[type(doc)]
    yield kind, name, doc.doc
    for p in getattr(doc, "params", []):
        yield "parameter", f"{name}.{p.name}", p.doc
    for p in getattr(doc, "ports", []):
        yield "port", f"{name}.{p.name}", p.doc
    for s in getattr(doc, "signals", []):
        yield "signal", f"{name}.{s.name}", s.doc
    for m in getattr(doc, "modports", []):
        yield "modport", f"{name}.{m.name}", m.doc
    for t in getattr(doc, "typedefs", []):
        yield "typedef", f"{name}.{t.name}", t.doc
        for v in t.values:
            yield "enum value", f"{name}.{t.name}.{v.name}", v.doc
        for f in t.fields:
            yield "struct field", f"{name}.{t.name}.{f.name}", f.doc
    for p in getattr(doc, "properties", []):
        yield "property", f"{name}.{p.name}", p.doc
    yield from _subroutines(getattr(doc, "subroutines", []) + getattr(doc, "methods", []), name)
    for c in getattr(doc, "classes", []):
        yield from _items(c, f"{name}.")


def check_files(paths: list, include_dirs: list | None = None):
    """:returns: ``(missing, total, errors)`` where ``missing`` is a list of
    ``(path, kind, name)`` and ``errors`` the messages of unparseable files."""
    missing, errors, total = [], [], 0
    for path in paths:
        try:
            docs = _parse_all(path, include_dirs)
        except (ValueError, OSError, RuntimeError) as e:
            errors.append(str(e))
            continue
        for doc in docs:
            for kind, name, text in _items(doc):
                total += 1
                if not documented(text):
                    missing.append((path, kind, name))
    return missing, total, errors
