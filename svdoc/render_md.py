"""Markdown renderer: Doc IR -> .md string that reads well on GitHub and in Obsidian."""

import re

from .ir import ClassDoc, Instance, InterfaceDoc, ModuleDoc, PackageDoc
from .render_diagram import render_hierarchy_mermaid, render_module_symbol_mermaid


def _diagram_section(mod: ModuleDoc, hierarchy: Instance | None) -> list:
    """Mermaid fenced blocks (render natively in Obsidian and GitHub)."""
    lines = ["## Diagram", "", "```mermaid", render_module_symbol_mermaid(mod).rstrip(), "```", ""]
    if hierarchy is not None and hierarchy.children:
        lines += ["## Hierarchy", "", "```mermaid", render_hierarchy_mermaid(hierarchy).rstrip(), "```", ""]
    return lines


def _text(doc: str | None) -> str:
    """Doc comment as Markdown: the Doxygen tags themselves are not shown."""
    text = re.sub(r"@brief[ \t]*", "", doc or "")
    text = re.sub(r"^@param(?:\[[\w,]+\])?[ \t]+(\S+)[ \t]*", r"- `\1`: ", text, flags=re.M)
    return re.sub(r"^@returns?\b[ \t]*", "Returns: ", text, flags=re.M).strip()


def _intro(doc) -> list:
    """Doc comment, then the file header comment (already Markdown)."""
    return [line for text in (_text(doc.doc), getattr(doc, "description", None)) if text for line in (text, "")]


def _row(*cells) -> str:
    """One table row; a ``|`` or line break inside a cell must not break the table."""
    return "| " + " | ".join(str(c or "").replace("|", "\\|").replace("\n", " ") for c in cells) + " |"


def _code(text: str | None) -> str:
    return f"`{text}`" if text else ""


def _type_cell(type_str: str, type_ref: str) -> str:
    """Relative-link cell, convention-based like the HTML renderer:
    ``pkg::member`` -> ``[pkg::member](pkg.md#member)`` (plain Markdown link,
    works in Obsidian and GitHub; target existence is not verified)."""
    if not type_ref:
        return _code(type_str)
    pkg, _, member = type_ref.partition("::")
    return f"[`{type_ref}`]({pkg}.md#{member})"


def _params_section(params) -> list:
    if not params:
        return []
    lines = [
        "## Parameters",
        "",
        "| Name | Type | Default | Description |",
        "|---|---|---|---|",
    ]
    for p in params:
        lines.append(_row(_code(p.name), _type_cell(p.type, p.type_ref), _code(p.default), _text(p.doc)))
    lines.append("")
    return lines


def _ports_section(ports) -> list:
    if not ports:
        return []
    lines = [
        "## Ports",
        "",
        "| Name | Direction | Type | Description |",
        "|---|---|---|---|",
    ]
    for p in ports:
        lines.append(_row(_code(p.name), p.direction, _type_cell(p.type, p.type_ref), _text(p.doc)))
    lines.append("")
    return lines


def render(mod: ModuleDoc, diagrams: bool = False, hierarchy: Instance | None = None) -> str:
    """Render a :class:`~svdoc.ir.ModuleDoc` to an Obsidian-friendly Markdown string.

    :param diagrams: Embed the module symbol diagram (and ``hierarchy`` if
        given and it has children) as Mermaid fenced blocks.
    :param hierarchy: Root :class:`~svdoc.ir.Instance` from ``build_hierarchy``.
    """
    lines = [f"# Module: `{mod.name}`", ""] + _intro(mod)
    lines += _params_section(mod.params)
    lines += _ports_section(mod.ports)
    if diagrams:
        lines += _diagram_section(mod, hierarchy)
    return "\n".join(lines)


def render_interface(iface: InterfaceDoc) -> str:
    """Render an :class:`~svdoc.ir.InterfaceDoc` to an Obsidian-friendly Markdown string."""
    lines = [f"# Interface: `{iface.name}`", ""] + _intro(iface)
    lines += _params_section(iface.params)
    lines += _ports_section(iface.ports)

    if iface.signals:
        lines += ["## Signals", "", "| Name | Type | Description |", "|---|---|---|"]
        for s in iface.signals:
            lines.append(_row(_code(s.name), _code(s.type), _text(s.doc)))
        lines.append("")

    if iface.modports:
        lines += ["## Modports", ""]
        for mp in iface.modports:
            lines.append(f"### `{mp.name}`")
            lines.append("")
            if mp.doc:
                lines += [_text(mp.doc), ""]
            lines += ["| Direction | Signals | Description |", "|---|---|---|"]
            for g in mp.port_groups:
                lines.append(_row(g.direction, ", ".join(map(_code, g.signals)), _text(g.doc)))
            lines.append("")

    return "\n".join(lines)


def render_package(pkg: PackageDoc) -> str:
    """Render a :class:`~svdoc.ir.PackageDoc` to an Obsidian-friendly Markdown string."""
    lines = [f"# Package: `{pkg.name}`", ""] + _intro(pkg)

    for t in pkg.typedefs:
        lines.append(f"## `{t.name}`")
        lines.append("")
        if t.doc:
            lines += [_text(t.doc), ""]

        if t.kind == "enum":
            lines.append(f"Enum (`{t.base_type}`)" if t.base_type else "Enum")
            lines += ["", "| Value | Number | Description |", "|---|---|---|"]
            for v in t.values:
                lines.append(_row(_code(v.name), v.value, _text(v.doc)))
            lines.append("")
        elif t.kind == "struct":
            lines.append("Packed struct")
            lines += ["", "| Field | Type | Description |", "|---|---|---|"]
            for f in t.fields:
                lines.append(_row(_code(f.name), _code(f.type), _text(f.doc)))
            lines.append("")
        else:
            lines.append(f"Alias for `{t.alias_type}`")
            lines.append("")

    for s in pkg.subroutines:
        lines.append(f"## `{s.name}`")
        lines.append("")
        if s.doc:
            lines += [_text(s.doc), ""]
        header = f"Function returning `{s.return_type}`" if s.kind == "function" else "Task"
        lines.append(header)
        lines.append("")
        if s.args:
            lines += ["| Name | Direction | Type | Description |", "|---|---|---|---|"]
            for a in s.args:
                lines.append(_row(_code(a.name), a.direction, _code(a.type), _text(a.doc)))
            lines.append("")

    for c in pkg.classes:
        label = "Virtual class" if c.is_virtual else "Class"
        lines += [f"## {label} `{c.name}`", ""] + _class_body(c, "###")

    return "\n".join(lines)


def _class_body(c: ClassDoc, level: str) -> list:
    """Shared body for a class, used by both the standalone page and package
    sections. ``level`` is the heading prefix for the class's sub-sections."""
    lines = _intro(c)
    if c.extends:
        lines += [f"Extends `{c.extends}`", ""]
    for sec in _params_section(c.params):
        lines.append(sec.replace("## ", f"{level} ", 1) if sec.startswith("## ") else sec)
    if c.properties:
        lines += [f"{level} Properties", "", "| Name | Type | Qualifiers | Description |", "|---|---|---|---|"]
        for p in c.properties:
            lines.append(_row(_code(p.name), _code(p.type), " ".join(p.qualifiers), _text(p.doc)))
        lines.append("")
    if c.methods:
        lines += [f"{level} Methods", ""]
        for s in c.methods:
            quals = " ".join(s.qualifiers)
            kind = f"function returning `{s.return_type}`" if s.kind == "function" and s.return_type else s.kind
            lines.append(f"{level}# `{s.name}`")
            lines.append("")
            if s.doc:
                lines += [_text(s.doc), ""]
            head = f"{quals + ' ' if quals else ''}{kind}"
            lines += [head[0].upper() + head[1:], ""]
            if s.args:
                lines += ["| Name | Direction | Type | Description |", "|---|---|---|---|"]
                for a in s.args:
                    lines.append(_row(_code(a.name), a.direction, _code(a.type), _text(a.doc)))
                lines.append("")
    return lines


def render_class(c: ClassDoc) -> str:
    """Render a :class:`~svdoc.ir.ClassDoc` to an Obsidian-friendly Markdown string."""
    label = "Virtual class" if c.is_virtual else "Class"
    return "\n".join([f"# {label}: `{c.name}`", ""] + _class_body(c, "##"))
