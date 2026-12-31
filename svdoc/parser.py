"""AST walker: pyslang SyntaxTree -> Doc IR. See PLAN.md Phase 1 (modules) and
Phase 2 (interfaces/modports).
"""

import fnmatch
import os
import re
import textwrap

import pyslang

if not hasattr(pyslang, "parsing"):
    raise ImportError(
        f"svdoc requires pyslang>=11.0.0 (submodule API), but the imported "
        f"pyslang ({getattr(pyslang, '__file__', '?')}) predates that split "
        f"(no pyslang.parsing). This usually means a venv with "
        f"--system-site-packages resolved pyslang from an older global "
        f"install (e.g. pinned by another package like siliconcompiler) "
        f"instead of installing svdoc's required version into the venv. "
        f"Fix: pip install --upgrade --force-reinstall 'pyslang>=11.0.0', "
        f"or recreate the venv without --system-site-packages."
    )

from .ir import (
    ClassDoc,
    ClassProperty,
    EnumValue,
    Instance,
    InterfaceDoc,
    Modport,
    ModportPortGroup,
    ModuleDoc,
    PackageDoc,
    Param,
    ParamValue,
    Port,
    PortConnection,
    Signal,
    StructField,
    Subroutine,
    Typedef,
)

_DOC_KINDS = (
    pyslang.parsing.TriviaKind.BlockComment,
    pyslang.parsing.TriviaKind.LineComment,
)


def _source_manager(include_dirs: list | None = None) -> pyslang.SourceManager:
    """Build a fresh SourceManager, optionally registered with directories to
    search for ```include`` targets that don't live next to the including
    file (e.g. a shared ``include/`` dir separate from per-module ``source/``
    dirs -- the layout PLAN.md's real-RTL testing found). A fresh instance is
    always used (never a shared/cached one) per the existing fromFile-caching
    gotcha noted elsewhere in this module."""
    sm = pyslang.SourceManager()
    for d in include_dirs or []:
        sm.addUserDirectories(d)
    return sm


def syntax_errors(tree) -> list:
    """Error-severity diagnostics only. Warnings (e.g. ``IgnoredMacroPaste``,
    common in real RTL using assertion macros) must not reject a file."""
    return [d for d in tree.diagnostics if d.isError()]


def diag_text(tree) -> str:
    """Human-readable slang errors for ``tree`` (file:line:col + source
    excerpt), for error messages -- the raw ``Diagnostic`` objects have no useful repr."""
    return "\n" + pyslang.DiagnosticEngine.reportAll(tree.sourceManager, syntax_errors(tree))


def _clean(text: str) -> str:
    """Strip comment delimiters (/** */, ///<, //) and leading '*'/whitespace."""
    text = text.strip()
    text = re.sub(r"^/\*\*?|\*/$", "", text)
    text = re.sub(r"^///<?|^//", "", text)
    lines = [re.sub(r"^\s*\*\s?", "", ln) for ln in text.splitlines()]
    return "\n".join(ln.strip() for ln in lines).strip()


def _leading_doc(node) -> str | None:
    """A node's own doc comment is the LAST block/line comment in its leading
    trivia, ignoring ``///<`` comments, which belong to the *previous* item
    (see _trailing_doc)."""
    doc = None
    for t in node.getFirstToken().trivia:
        if t.kind in _DOC_KINDS and not t.getRawText().startswith("///<"):
            doc = t.getRawText()
    return _clean(doc) if doc else None


def _type_str(node) -> str:
    """str(node) includes leading trivia (whitespace, and any comments that
    belong to a preceding sibling's trailing ///< doc) -- strip comment lines
    so only the actual type text remains."""
    text = re.sub(r"//.*", "", str(node))
    return " ".join(text.split())


def _trailing_doc(next_node) -> str | None:
    """Doxygen ///< trailing comments attach as leading trivia on the *next*
    item in the list (see Phase 0 spike findings in PLAN.md). Only a comment
    on the same line counts: one after a line break (e.g. a section banner)
    is not the previous item's doc."""
    tok = next_node.getFirstToken() if hasattr(next_node, "getFirstToken") else next_node
    for t in tok.trivia:
        if t.kind == pyslang.parsing.TriviaKind.LineComment:
            return _clean(t.getRawText())
        if t.kind == pyslang.parsing.TriviaKind.EndOfLine:
            break
    return None


def _declarator_docs(declarators, next_node) -> list:
    """``(declarator, doc)`` for every name in one declaration (``logic a, b;``).
    Each takes its own trailing comment, else the one ending the declaration."""
    names = [d for d in declarators if hasattr(d, "name")]
    last = _trailing_doc(next_node)
    return [(d, (_trailing_doc(names[i + 1]) if i + 1 < len(names) else None) or last) for i, d in enumerate(names)]


def _parse_params(header) -> list:
    if not header.parameters:
        return []
    params = []
    decls = [d for d in header.parameters.declarations if d.kind == pyslang.syntax.SyntaxKind.ParameterDeclaration]
    for i, d in enumerate(decls):
        next_node = decls[i + 1] if i + 1 < len(decls) else header.parameters.closeParen
        for declarator, doc in _declarator_docs(d.declarators, next_node):
            params.append(
                Param(
                    name=declarator.name.valueText,
                    type=_type_str(d.type),
                    default=_type_str(declarator.initializer.expr) if declarator.initializer else None,
                    doc=doc,
                )
            )
    return params


def _port_direction_and_type(port_header) -> tuple:
    """Port headers come in different syntax shapes depending on whether the
    port is a plain data type (VariablePortHeader, has .direction/.dataType)
    or an interface reference (InterfacePortHeader, e.g. `some_if.modport
    name` -- no direction, "type" is the interface[.modport] name instead)."""
    if port_header.kind == pyslang.syntax.SyntaxKind.InterfacePortHeader:
        iface_name = _type_str(port_header.nameOrKeyword)
        modport = _type_str(port_header.modport) if port_header.modport else ""
        return "interface", f"{iface_name}{modport}"
    return port_header.direction.valueText, _type_str(port_header.dataType)


def _parse_ports(header) -> list:
    if not header.ports:
        return []
    ports = []
    port_decls = [p for p in header.ports.ports if hasattr(p, "declarator")]
    for i, p in enumerate(port_decls):
        next_node = port_decls[i + 1] if i + 1 < len(port_decls) else header.ports.closeParen
        direction, type_str = _port_direction_and_type(p.header)
        ports.append(
            Port(
                name=p.declarator.name.valueText,
                direction=direction,
                type=type_str,
                doc=_trailing_doc(next_node),
            )
        )
    return ports


def _find_declaration(tree, kind):
    return next(m for m in tree.root.members if m.kind == kind)


_HEADER = re.compile(r"\s*(/\*.*?\*/|//[^\n]*(?:\n[ \t]*//[^\n]*)*)", re.S)
_DECLARES = re.compile(r"\s*(\(\*|(virtual\s+)?class\b|(macro)?module\b|interface\b|package\b)")
_BANNER = re.compile(r"\s*([=\-*#/~_]{3,}|@file\b.*)?\s*")


def _file_description(path: str) -> str | None:
    """The comment at the top of the file, unless it is the doc comment of the
    declaration that directly follows it. Markdown is kept."""
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        source = f.read()
    match = _HEADER.match(source)
    if not match or _DECLARES.match(source, match.end()):
        return None
    raw = match[1]
    if raw.startswith("/*"):
        lines = raw[2:-2].split("\n")
        lines[0] = lines[0].lstrip("*!")
        rest = [ln for ln in lines[1:] if ln.strip()]
        if rest and all(ln.lstrip().startswith("*") for ln in rest):  # " * text" style
            lines[1:] = [re.sub(r"^\s*\*? ?", "", ln) for ln in lines[1:]]
    else:
        lines = [re.sub(r"^\s*//[/!<]? ?", "", ln) for ln in raw.split("\n")]
    lines = [lines[0].strip(), *textwrap.dedent("\n".join(lines[1:])).split("\n")]

    name = os.path.basename(path)
    while lines and (lines[0].strip() == name or _BANNER.fullmatch(lines[0])):
        lines.pop(0)
    while lines and _BANNER.fullmatch(lines[-1]):
        lines.pop()
    paragraphs = re.split(r"\n\s*\n", "\n".join(ln.rstrip() for ln in lines))
    text = "\n\n".join(p for p in paragraphs if "Copyright" not in p and "SPDX-" not in p)
    return text.strip("\n") or None


def _describe(doc, path: str):
    doc.description = _file_description(path)
    return doc


def parse_module(path: str, include_dirs: list | None = None) -> ModuleDoc:
    """Parse a ``.sv`` file containing a single module declaration.

    :param path: Path to the ``.sv`` file. Only the first module found in the
        file is parsed.
    :param include_dirs: Optional directories to search for ```include``
        targets that don't live alongside ``path`` (e.g. a shared
        ``include/`` directory). ```include``s resolve automatically without
        this when the included file is in the same directory as ``path``.
    :returns: The module's :class:`~svdoc.ir.ModuleDoc`.
    :raises ValueError: If the file fails to parse cleanly.
    """
    # fromFile's default SourceManager caches file contents by path across
    # calls in the same process, so a fresh SourceManager avoids seeing a
    # stale read of a file that was modified earlier in this process
    # (e.g. by --fix, or in tests that fix then re-parse the same path).
    tree = pyslang.syntax.SyntaxTree.fromFile(path, _source_manager(include_dirs))
    if syntax_errors(tree):
        raise ValueError(f"parse errors in {path}: {diag_text(tree)}")

    return _describe(_module_doc(_find_declaration(tree, pyslang.syntax.SyntaxKind.ModuleDeclaration)), path)


def _module_doc(mod) -> ModuleDoc:
    header = mod.header
    return ModuleDoc(
        name=header.name.valueText,
        doc=_leading_doc(mod),
        params=_parse_params(header),
        ports=_parse_ports(header),
    )


def parse_file(path: str, include_dirs: list | None = None):
    """Parse a ``.sv`` file containing a single module, interface, or package.

    Dispatches to :func:`parse_module`, :func:`parse_interface`, or
    :func:`parse_package` based on the syntax kind of the first top-level
    declaration found.

    :param path: Path to the ``.sv`` file.
    :param include_dirs: Optional directories to search for ```include``
        targets that don't live alongside ``path``.
    :returns: A :class:`~svdoc.ir.ModuleDoc`, :class:`~svdoc.ir.InterfaceDoc`,
        or :class:`~svdoc.ir.PackageDoc`, matching whichever construct was found.
    :raises ValueError: If the file fails to parse cleanly.
    """
    tree = pyslang.syntax.SyntaxTree.fromFile(path, _source_manager(include_dirs))
    if syntax_errors(tree):
        raise ValueError(f"parse errors in {path}: {diag_text(tree)}")
    sk = pyslang.syntax.SyntaxKind
    documented = (sk.ModuleDeclaration, sk.InterfaceDeclaration, sk.PackageDeclaration, sk.ClassDeclaration)
    kind = next((m.kind for m in tree.root.members if m.kind in documented), None)
    if kind is None:  # e.g. everything `ifdef'd out, bind-only, or a program-only file
        raise ValueError(f"no module, interface, package, or class declaration found in {path}")
    if kind == pyslang.syntax.SyntaxKind.ClassDeclaration:
        return parse_class(path, include_dirs)
    if kind == pyslang.syntax.SyntaxKind.InterfaceDeclaration:
        return parse_interface(path, include_dirs)
    if kind == pyslang.syntax.SyntaxKind.PackageDeclaration:
        return parse_package(path, include_dirs)
    return parse_module(path, include_dirs)


def resolve_types(doc, paths: list, include_dirs: list | None = None) -> None:
    """Resolve cross-file port types by elaborating a full ``Compilation``.

    Given a :class:`~svdoc.ir.ModuleDoc` (or :class:`~svdoc.ir.InterfaceDoc`)
    already parsed from a single file via :func:`parse_module` /
    :func:`parse_file`, and the full list of files it should be elaborated
    alongside (e.g. packages it imports types from), patches each
    :class:`~svdoc.ir.Port`'s ``type_ref`` with the fully-qualified
    ``"package::type"`` name for any port whose type resolves to a type
    defined in another file. Mutates ``doc`` in place.

    Only meaningful for modules today: a bare interface never becomes an
    elaborated top-level instance, so this is a no-op when ``doc.name`` can't
    be found among the compilation's top instances.

    :param doc: An already-parsed module (or interface) doc to patch in place.
    :param paths: All ``.sv`` files needed to elaborate ``doc``, including the
        file it was originally parsed from.
    :param include_dirs: Optional directories to search for ```include``
        targets that don't live alongside any file in ``paths`` (e.g. a
        shared ``include/`` directory separate from per-module source dirs).
    :raises ValueError: If any of the given files fails to parse cleanly.
    """
    # Without an explicit topModules list, slang only elaborates modules that
    # nothing else instantiates -- e.g. in a full multi-module design, most
    # modules are instantiated by something else and would silently vanish
    # from topInstances, making resolve_types() a no-op for them. Forcing
    # doc.name as an explicit top module means it's elaborated on its own
    # regardless of whether other files in `paths` also instantiate it.
    opts = pyslang.ast.CompilationOptions()
    opts.topModules = {doc.name}
    bag = pyslang.Bag()
    bag.compilationOptions = opts

    sm = _source_manager(include_dirs)
    comp = pyslang.ast.Compilation(bag)
    for p in paths:
        tree = pyslang.syntax.SyntaxTree.fromFile(p, sm)
        if syntax_errors(tree):
            raise ValueError(f"parse errors in {p}: {diag_text(tree)}")
        comp.addSyntaxTree(tree)

    inst = next((i for i in comp.getRoot().topInstances if i.name == doc.name), None)
    if inst is None:
        return

    # Two port symbol shapes: plain data-type ports (SymbolKind.Port, has
    # .type) resolve to a package-qualified type string like "pkg::type".
    # Interface-typed ports (SymbolKind.InterfacePort, e.g. `some_if.modport
    # name`) have no .type but do have .interfaceDef/.modport -- resolved the
    # same way into "ifname::modport" so the HTML renderer's existing
    # pkg::type cross-linking machinery (_type_cell) handles both uniformly.
    resolved = {}
    interface_ports = {}  # port name -> (interface name, modport name)
    for p in inst.body.portList:
        if hasattr(p, "type"):
            resolved[p.name] = str(p.type)
        elif p.kind == pyslang.ast.SymbolKind.InterfacePort and p.interfaceDef:
            resolved[p.name] = f"{p.interfaceDef.name}::{p.modport}"
            interface_ports[p.name] = (p.interfaceDef.name, str(p.modport))

    # For an inline HTML preview of the modport's ins/outs (not just a link
    # to it), parse whichever of `paths` is that interface and grab the
    # matching Modport object directly -- skip files that don't parse as an
    # interface (modules/packages among `paths`), and only do this for
    # interfaces actually referenced by a port, not every file.
    needed_interfaces = {iface for iface, _ in interface_ports.values()}
    interface_docs = {}
    for p in paths:
        if not needed_interfaces:
            break
        parsed = parse_file(p, include_dirs)
        if isinstance(parsed, InterfaceDoc) and parsed.name in needed_interfaces:
            interface_docs[parsed.name] = parsed
            needed_interfaces.discard(parsed.name)

    for port in doc.ports:
        type_str = resolved.get(port.name)
        if type_str and "::" in type_str:
            port.type_ref = type_str
        if port.name in interface_ports:
            iface_name, modport_name = interface_ports[port.name]
            iface_doc = interface_docs.get(iface_name)
            if iface_doc:
                port.modport_preview = next(
                    (mp for mp in iface_doc.modports if mp.name == modport_name),
                    None,
                )


def _port_connection_text(inst_sym, port) -> str | None:
    conn = inst_sym.getPortConnection(port)
    if conn is None or conn.expression is None:
        return None
    expr = conn.expression
    # An output/inout port's connection is wrapped in an internal Assignment
    # expression (lvalue = port) rather than being the connected expression
    # itself -- unwrap to .left to get the actual connected signal text.
    if expr.kind == pyslang.ast.ExpressionKind.Assignment:
        expr = expr.left
    return str(expr.syntax) if expr.syntax else None


def _build_port_connection(inst_sym, p) -> PortConnection:
    # Interface-typed ports bind to a (interface instance, modport) pair
    # rather than a data expression -- getPortConnection().expression is
    # always None for these, so read the binding straight off the port
    # symbol's own .connection instead.
    if p.kind == pyslang.ast.SymbolKind.InterfacePort:
        conn = p.connection
        if conn is not None:
            iface_inst, modport = conn
            return PortConnection(
                name=p.name,
                expr=None,
                interface_instance=iface_inst.name,
                modport=modport.name,
            )
        return PortConnection(name=p.name, expr=None)
    return PortConnection(name=p.name, expr=_port_connection_text(inst_sym, p))


def _build_instance(inst_sym) -> Instance:
    params = [
        ParamValue(name=p.name, value=str(p.value))
        for p in inst_sym.body.parameters
        if p.kind == pyslang.ast.SymbolKind.Parameter
    ]
    connections = [_build_port_connection(inst_sym, p) for p in inst_sym.body.portList]
    instance = Instance(
        path=inst_sym.body.hierarchicalPath,
        name=inst_sym.name,
        module=inst_sym.body.definition.name,
        params=params,
        connections=connections,
        is_interface=inst_sym.body.definition.definitionKind == pyslang.ast.DefinitionKind.Interface,
    )

    def visit_child(node):
        if node is inst_sym:
            return None
        if node.kind == pyslang.ast.SymbolKind.Instance:
            instance.children.append(_build_instance(node))
            return pyslang.ast.VisitAction.Skip
        return None

    inst_sym.visit(visit_child)
    return instance


def _prune(inst: Instance, globs: list) -> None:
    inst.children = [c for c in inst.children if not any(fnmatch.fnmatchcase(c.module, g) for g in globs)]
    for child in inst.children:
        _prune(child, globs)


def build_hierarchy(
    module_name: str,
    paths: list,
    include_dirs: list | None = None,
    params: dict | None = None,
    defines: list | None = None,
    exclude: list | None = None,
) -> Instance:
    """Elaborate ``module_name`` as top and build its instance hierarchy.

    Walks the elaborated instance tree (via ``Symbol.visit``), including
    instances expanded from ``generate`` blocks, and records each instance's
    resolved (post-override) parameter values and port connection
    expressions.

    :param module_name: Name of the module to elaborate as the hierarchy root.
    :param paths: All ``.sv`` files needed to elaborate it (the module itself
        plus anything it instantiates, directly or transitively).
    :param include_dirs: Optional directories to search for ```include``
        targets that don't live alongside any file in ``paths``.
    :param params: Parameter overrides for the top module, name -> value
        expression as written in SystemVerilog.
    :param defines: Preprocessor macros, ``"NAME"`` or ``"NAME=VALUE"``.
    :param exclude: Glob patterns of module names to leave out, together with
        everything below them.
    :returns: The root :class:`~svdoc.ir.Instance`, with ``children`` nested
        to match the real instantiation tree.
    :raises ValueError: If any of the given files fails to parse cleanly, or a
        parameter override names no parameter of the top or has a bad value.
    :raises LookupError: If ``module_name`` isn't found as a top instance
        after elaboration.
    """
    opts = pyslang.ast.CompilationOptions()
    opts.topModules = {module_name}
    opts.paramOverrides = [f"{name}={value}" for name, value in (params or {}).items()]
    ppo = pyslang.parsing.PreprocessorOptions()
    ppo.predefines = list(defines or [])
    bag = pyslang.Bag()
    bag.compilationOptions = opts
    bag.preprocessorOptions = ppo

    sm = _source_manager(include_dirs)
    comp = pyslang.ast.Compilation(bag)
    for p in paths:
        tree = pyslang.syntax.SyntaxTree.fromFile(p, sm, bag)
        if syntax_errors(tree):
            raise ValueError(f"parse errors in {p}: {diag_text(tree)}")
        comp.addSyntaxTree(tree)

    top = next((i for i in comp.getRoot().topInstances if i.name == module_name), None)
    if top is None:
        raise LookupError(f"{module_name!r} not found as a top instance")
    root = _build_instance(top)
    values = {p.name: p.value for p in root.params}
    for name, value in (params or {}).items():
        if name not in values:
            raise ValueError(f"{module_name} has no parameter {name!r}")
        if values[name] in ("", "<unset>"):
            raise ValueError(f"bad value for parameter {name} of {module_name}: {value!r}")
    _prune(root, exclude or [])
    return root


def parse_interface(path: str, include_dirs: list | None = None) -> InterfaceDoc:
    """Parse a ``.sv`` file containing a single interface declaration.

    :param path: Path to the ``.sv`` file. Only the first interface found in
        the file is parsed.
    :param include_dirs: Optional directories to search for ```include``
        targets that don't live alongside ``path``.
    :returns: The interface's :class:`~svdoc.ir.InterfaceDoc`, including its
        signals and modports.
    :raises ValueError: If the file fails to parse cleanly.
    """
    tree = pyslang.syntax.SyntaxTree.fromFile(path, _source_manager(include_dirs))
    if syntax_errors(tree):
        raise ValueError(f"parse errors in {path}: {diag_text(tree)}")

    return _describe(_interface_doc(_find_declaration(tree, pyslang.syntax.SyntaxKind.InterfaceDeclaration)), path)


def _interface_doc(iface) -> InterfaceDoc:
    header = iface.header
    doc = InterfaceDoc(
        name=header.name.valueText,
        doc=_leading_doc(iface),
        params=_parse_params(header),
        ports=_parse_ports(header),
    )

    members = list(iface.members)
    for i, m in enumerate(members):
        next_node = members[i + 1] if i + 1 < len(members) else iface.endmodule
        if m.kind in (pyslang.syntax.SyntaxKind.DataDeclaration, pyslang.syntax.SyntaxKind.NetDeclaration):
            type_str = _type_str(m.type)
            if m.kind == pyslang.syntax.SyntaxKind.NetDeclaration:
                type_str = f"{m.netType.valueText} {type_str}".strip()
            for d, ddoc in _declarator_docs(m.declarators, next_node):
                doc.signals.append(Signal(name=d.name.valueText, type=type_str, doc=ddoc))
        elif m.kind == pyslang.syntax.SyntaxKind.ModportDeclaration:
            for item in (x for x in m.items if hasattr(x, "name")):
                modport = Modport(name=item.name.valueText, doc=_leading_doc(m))
                raw_groups = [g for g in item.ports.ports if hasattr(g, "direction")]
                for j, g in enumerate(raw_groups):
                    group_next = raw_groups[j + 1] if j + 1 < len(raw_groups) else item.ports.closeParen
                    # g.ports is comma-interleaved (ModportNamedPort nodes plus
                    # comma tokens) when a direction covers multiple signals
                    # (e.g. "input a, b, c") -- filter to named-port nodes only.
                    signal_names = [p.name.valueText for p in g.ports if hasattr(p, "name")]
                    modport.port_groups.append(
                        ModportPortGroup(
                            direction=g.direction.valueText,
                            signals=signal_names,
                            doc=_trailing_doc(group_next),
                        )
                    )
                doc.modports.append(modport)

    return doc


def _parse_enum_values(enum_type) -> list:
    # members is comma-interleaved (like params/ports) -- filter to just the
    # declarators so "next item" lookups skip over comma tokens, same fix as
    # the param/port comma-interleaving bug found in Phase 1's --fix.
    decls = [n for n in enum_type.members if hasattr(n, "name")]
    values = []
    for i, n in enumerate(decls):
        next_node = decls[i + 1] if i + 1 < len(decls) else enum_type.closeBrace
        values.append(
            EnumValue(
                name=n.name.valueText,
                value=_type_str(n.initializer.expr) if n.initializer else None,
                doc=_trailing_doc(next_node),
            )
        )
    return values


def _parse_struct_fields(struct_type) -> list:
    raw = list(struct_type.members)
    fields = []
    for i, f in enumerate(raw):
        next_node = raw[i + 1] if i + 1 < len(raw) else struct_type.closeBrace
        for d, doc in _declarator_docs(f.declarators, next_node):
            fields.append(StructField(name=d.name.valueText, type=_type_str(f.type), doc=doc))
    return fields


def _parse_subroutine_args(port_list) -> list:
    if port_list is None:
        return []
    # comma-interleaved like params/ports/enum members -- filter to
    # declarators first so next-item lookups skip over comma tokens.
    decls = [p for p in port_list.ports if hasattr(p, "declarator")]
    args = []
    for i, p in enumerate(decls):
        next_node = decls[i + 1] if i + 1 < len(decls) else port_list.closeParen
        args.append(
            Port(
                name=p.declarator.name.valueText,
                direction=p.direction.valueText if p.direction else "input",
                type=_type_str(p.dataType),
                doc=_trailing_doc(next_node),
            )
        )
    return args


def _parse_subroutine(m, kind: str) -> Subroutine:
    proto = m.prototype
    return_type = _type_str(proto.returnType) if kind == "function" else None
    return Subroutine(
        name=str(proto.name).strip(),
        doc=_leading_doc(m),
        kind=kind,
        return_type=return_type,
        args=_parse_subroutine_args(proto.portList),
    )


def parse_package(path: str, include_dirs: list | None = None) -> PackageDoc:
    """Parse a ``.sv`` file containing a single package declaration.

    :param path: Path to the ``.sv`` file. Only the first package found in
        the file is parsed.
    :param include_dirs: Optional directories to search for ```include``
        targets that don't live alongside ``path``.
    :returns: The package's :class:`~svdoc.ir.PackageDoc`, including its
        typedefs (enums, structs, aliases) and subroutines (functions, tasks).
    :raises ValueError: If the file fails to parse cleanly.
    """
    tree = pyslang.syntax.SyntaxTree.fromFile(path, _source_manager(include_dirs))
    if syntax_errors(tree):
        raise ValueError(f"parse errors in {path}: {diag_text(tree)}")

    return _describe(_package_doc(_find_declaration(tree, pyslang.syntax.SyntaxKind.PackageDeclaration)), path)


def _package_doc(pkg) -> PackageDoc:
    doc = PackageDoc(name=pkg.header.name.valueText, doc=_leading_doc(pkg))

    members = list(pkg.members)
    for i, m in enumerate(members):
        next_node = members[i + 1] if i + 1 < len(members) else pkg.endmodule
        if m.kind == pyslang.syntax.SyntaxKind.FunctionDeclaration:
            doc.subroutines.append(_parse_subroutine(m, "function"))
        elif m.kind == pyslang.syntax.SyntaxKind.TaskDeclaration:
            doc.subroutines.append(_parse_subroutine(m, "task"))
        elif m.kind == pyslang.syntax.SyntaxKind.ClassDeclaration:
            doc.classes.append(_parse_class_node(m))
        elif m.kind == pyslang.syntax.SyntaxKind.TypedefDeclaration:
            if m.type.kind == pyslang.syntax.SyntaxKind.EnumType:
                doc.typedefs.append(
                    Typedef(
                        name=m.name.valueText,
                        doc=_leading_doc(m),
                        kind="enum",
                        base_type=_type_str(m.type.baseType) if m.type.baseType else None,
                        values=_parse_enum_values(m.type),
                    )
                )
            elif m.type.kind == pyslang.syntax.SyntaxKind.StructType:
                doc.typedefs.append(
                    Typedef(
                        name=m.name.valueText,
                        doc=_leading_doc(m),
                        kind="struct",
                        fields=_parse_struct_fields(m.type),
                    )
                )
            else:
                doc.typedefs.append(
                    Typedef(
                        name=m.name.valueText,
                        doc=_trailing_doc(next_node) or _leading_doc(m),
                        kind="alias",
                        alias_type=_type_str(m.type),
                    )
                )

    return doc


def _parse_class_params(cls) -> list:
    if not cls.parameters:
        return []
    sk = pyslang.syntax.SyntaxKind
    decls = [d for d in cls.parameters.declarations if d.kind in (sk.ParameterDeclaration, sk.TypeParameterDeclaration)]
    params = []
    for i, d in enumerate(decls):
        next_node = decls[i + 1] if i + 1 < len(decls) else cls.parameters.closeParen
        dr = d.declarators[0]
        if d.kind == sk.TypeParameterDeclaration:
            ptype = "type"
            init = dr.assignment.type if dr.assignment else None
        else:
            ptype = _type_str(d.type)
            init = dr.initializer.expr if dr.initializer else None
        params.append(
            Param(
                name=dr.name.valueText,
                type=ptype,
                default=_type_str(init) if init is not None else None,
                doc=_trailing_doc(next_node),
            )
        )
    return params


def _parse_class_node(cls) -> ClassDoc:
    sk = pyslang.syntax.SyntaxKind
    doc = ClassDoc(
        name=cls.name.valueText,
        doc=_leading_doc(cls),
        extends=_type_str(cls.extendsClause.baseName) if cls.extendsClause else None,
        is_virtual=cls.virtualOrInterface is not None and cls.virtualOrInterface.valueText == "virtual",
        params=_parse_class_params(cls),
    )
    items = list(cls.items)
    for i, m in enumerate(items):
        next_node = items[i + 1] if i + 1 < len(items) else cls.endClass
        quals = [q.valueText for q in m.qualifiers] if hasattr(m, "qualifiers") else []
        if m.kind == sk.ClassPropertyDeclaration and m.declaration.kind == sk.DataDeclaration:
            d = m.declaration
            # trailing ///< on the next item wins, else the item's own leading doc
            pdoc = _trailing_doc(next_node) or _leading_doc(m)
            for dr in d.declarators:
                if not hasattr(dr, "name"):  # comma tokens interleave with declarators
                    continue
                doc.properties.append(
                    ClassProperty(name=dr.name.valueText, type=_type_str(d.type), doc=pdoc, qualifiers=quals)
                )
        elif m.kind == sk.ClassMethodDeclaration:
            d = m.declaration
            sub = _parse_subroutine(d, "function" if d.kind == sk.FunctionDeclaration else "task")
            sub.doc = _leading_doc(m)
            sub.qualifiers = quals
            doc.methods.append(sub)
        elif m.kind == sk.ClassMethodPrototype:
            p = m.prototype
            kind = "function" if p.keyword.valueText == "function" else "task"
            doc.methods.append(
                Subroutine(
                    name=str(p.name).strip(),
                    doc=_leading_doc(m),
                    kind=kind,
                    return_type=_type_str(p.returnType) if kind == "function" else None,
                    args=_parse_subroutine_args(p.portList),
                    qualifiers=quals,
                )
            )
    return doc


def parse_class(path: str, include_dirs: list | None = None) -> ClassDoc:
    """Parse a ``.sv`` file whose first top-level declaration is a class.

    :param path: Path to the ``.sv`` file. Only the first class is parsed.
    :param include_dirs: Optional ```include`` search directories.
    :returns: The class's :class:`~svdoc.ir.ClassDoc` (parameters, properties,
        methods, base class).
    :raises ValueError: If the file fails to parse cleanly.
    """
    tree = pyslang.syntax.SyntaxTree.fromFile(path, _source_manager(include_dirs))
    if syntax_errors(tree):
        raise ValueError(f"parse errors in {path}: {diag_text(tree)}")
    return _describe(_parse_class_node(_find_declaration(tree, pyslang.syntax.SyntaxKind.ClassDeclaration)), path)


def _parse_all(path: str, include_dirs: list | None = None) -> list:
    """Docs for *every* top-level construct in ``path`` (``parse_file`` returns
    only the first). Empty if the file has none."""
    tree = pyslang.syntax.SyntaxTree.fromFile(path, _source_manager(include_dirs))
    if syntax_errors(tree):
        raise ValueError(f"parse errors in {path}: {diag_text(tree)}")
    sk = pyslang.syntax.SyntaxKind
    parsers = {
        sk.ModuleDeclaration: _module_doc,
        sk.InterfaceDeclaration: _interface_doc,
        sk.PackageDeclaration: _package_doc,
        sk.ClassDeclaration: _parse_class_node,
    }
    docs = [parsers[m.kind](m) for m in tree.root.members if m.kind in parsers]
    if docs:
        _describe(docs[0], path)
    return docs
