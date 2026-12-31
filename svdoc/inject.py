"""svdoc inject: fill marked regions of hand-written Markdown from the source.

A region looks like::

    <!-- svdoc:begin fifo ports -->
    ...generated...
    <!-- svdoc:end -->
"""

import re
import warnings

from .ir import ModuleDoc
from .parser import _parse_all, build_hierarchy
from .render_diagram import DEFAULT_MAX_DEPTH, render_hierarchy_mermaid, render_module_symbol_mermaid
from .render_md import _params_section, _ports_section

_BEGIN = re.compile(r"<!--\s*svdoc:begin\s+(\S+)\s+(\S+?)((?:\s+\S+?)*?)\s*-->")
_END = re.compile(r"<!--\s*svdoc:end\s*-->")
_FENCE = re.compile(r"(`{3,}|~{3,})(.*)")
_TABLES = {"ports": _ports_section, "params": _params_section}
SECTIONS = (*_TABLES, "symbol", "hierarchy")


def index_sources(paths: list, include_dirs: list | None = None) -> dict:
    """Construct name -> doc over all ``paths``; the first definition wins."""
    docs = {}
    for path in paths:
        for doc in _parse_all(path, include_dirs):
            if doc.name in docs:
                warnings.warn(f"{path}: '{doc.name}' already defined earlier, ignored", stacklevel=2)
            docs.setdefault(doc.name, doc)
    return docs


def _hierarchy_options(options: list):
    """``key=value`` words of a hierarchy marker -> (max_depth, build_hierarchy kwargs)."""
    max_depth, params, defines, exclude = DEFAULT_MAX_DEPTH, {}, [], []
    for word in options:
        key, eq, value = word.partition("=")
        if key == "max-depth" and value.isdigit():
            max_depth = int(value)
        elif key == "exclude" and value:
            exclude.append(value)
        elif key == "define" and value:
            defines.append(value)
        elif key == "param" and "=" in value:
            params.update([value.split("=", 1)])
        else:
            usage = "max-depth=N, exclude=GLOB, param=NAME=VALUE, define=NAME"
            raise ValueError(f"bad hierarchy option '{word}' ({usage})")
    return max_depth, {"params": params, "defines": defines, "exclude": exclude}


def _section(name: str, section: str, options: list, docs: dict, src: list, include_dirs) -> list:
    if options and section != "hierarchy":
        raise ValueError(f"section '{section}' takes no options")
    if section not in SECTIONS:
        raise ValueError(f"unknown section '{section}' (one of: {', '.join(SECTIONS)})")
    doc = docs.get(name)
    if doc is None:
        raise ValueError(f"no construct named '{name}' in the --src files")
    if section in _TABLES:
        items = getattr(doc, section, None)
        if items is None:
            raise ValueError(f"'{name}' has no {section} section")
        # drop the renderer's own heading and trailing blank line: the page writes its own heading
        return _TABLES[section](items)[2:-1] or [f"*No {section}.*"]
    if not isinstance(doc, ModuleDoc):
        raise ValueError(f"'{section}' needs a module, '{name}' is not one")
    if section == "symbol":
        diagram = render_module_symbol_mermaid(doc)
    else:
        max_depth, kwargs = _hierarchy_options(options)
        diagram = render_hierarchy_mermaid(build_hierarchy(name, src, include_dirs, **kwargs), max_depth=max_depth)
    return ["```mermaid", *diagram.rstrip().split("\n"), "```"]


def inject_text(text: str, docs: dict, src: list, include_dirs: list | None = None):
    """Regenerate every region of ``text``. Markers inside fenced code blocks
    (examples in the docs) are left alone.

    :returns: ``(new_text, regions, stale)``; ``stale`` lists ``"line N: name section"``.
    :raises ValueError: on a malformed or unclosed marker, or an unknown name/section.
    """
    nl = "\r\n" if "\r\n" in text else "\n"
    out, stale, regions = [], [], 0
    fence = None
    region = None  # (line number, name, section, options, indent, old lines)
    for number, line in enumerate(text.splitlines(keepends=True), 1):
        stripped = line.strip()
        if region:
            if _BEGIN.fullmatch(stripped):
                raise ValueError(f"line {number}: svdoc:begin inside the region opened on line {region[0]}")
            if not _END.fullmatch(stripped):
                region[5].append(line)
                continue
            start, name, section, options, indent, old = region
            try:
                new = [indent + ln + nl for ln in _section(name, section, options, docs, src, include_dirs)]
            except (ValueError, LookupError) as e:
                raise ValueError(f"line {start}: {e}") from e
            if new != old:
                stale.append(f"line {start}: {name} {section}")
            out += new
            out.append(line)
            region = None
            regions += 1
            continue
        out.append(line)
        mark = _FENCE.match(stripped)
        if fence:
            if mark and mark[1].startswith(fence) and not mark[2].strip():
                fence = None
        elif mark:
            fence = mark[1]
        elif stripped.startswith("<!--") and "svdoc:" in stripped:
            begin = _BEGIN.fullmatch(stripped)
            if not begin:
                raise ValueError(f"line {number}: bad svdoc marker: {stripped}")
            region = (number, begin[1], begin[2], begin[3].split(), line[: len(line) - len(line.lstrip())], [])
    if region:
        raise ValueError(f"line {region[0]}: svdoc:begin without svdoc:end")
    return "".join(out), regions, stale
