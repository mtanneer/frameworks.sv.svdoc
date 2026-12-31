"""svdoc CLI (v1): `svdoc <file.sv>` prints to terminal; `--out md`/`--out html`
writes a file; `svdoc build <files...>` writes a multi-page linked HTML site.
"""

import argparse
import fnmatch
import pathlib
import sys

from . import render_diagram, render_html, render_md
from .build import build_site
from .check import check_files
from .fixer import _write_atomic, fix_file
from .inject import SECTIONS, index_sources, inject_text
from .ir import ClassDoc, InterfaceDoc, ModuleDoc, PackageDoc
from .parser import build_hierarchy, parse_file, resolve_types

_RENDERERS = {
    "md": {
        ModuleDoc: render_md.render,
        InterfaceDoc: render_md.render_interface,
        PackageDoc: render_md.render_package,
        ClassDoc: render_md.render_class,
    },
    "html": {
        ModuleDoc: render_html.render,
        InterfaceDoc: render_html.render_interface,
        PackageDoc: render_html.render_package,
        ClassDoc: render_html.render_class,
    },
}
_EXTENSIONS = {"md": ".md", "html": ".html", "mmd": ".mmd", "dot": ".dot"}
_SYMBOL_RENDERERS = {
    "mmd": render_diagram.render_module_symbol_mermaid,
    "dot": render_diagram.render_module_symbol_dot,
}
_HIERARCHY_RENDERERS = {
    "mmd": render_diagram.render_hierarchy_mermaid,
    "dot": render_diagram.render_hierarchy_dot,
}


def _run_single(args):
    if args.fix:
        changed = fix_file(args.file, args.include_dir)
        print(f"{'fixed' if changed else 'no changes needed for'} {args.file}")
        return

    doc = parse_file(args.file, args.include_dir)
    if args.more_files and isinstance(doc, ModuleDoc):
        resolve_types(doc, [args.file] + args.more_files, args.include_dir)

    if args.out in _SYMBOL_RENDERERS:
        if not isinstance(doc, ModuleDoc):
            sys.exit(f"--out {args.out} only supports modules, not {type(doc).__name__}")
        text = _SYMBOL_RENDERERS[args.out](doc)
        out_path = pathlib.Path(args.file).with_suffix(_EXTENSIONS[args.out])
        out_path.write_text(text)
        print(f"wrote {out_path}")
    elif args.out:
        if args.diagrams and isinstance(doc, ModuleDoc) and args.out in ("md", "html"):
            text = _RENDERERS[args.out][ModuleDoc](doc, diagrams=True)
        else:
            text = _RENDERERS[args.out][type(doc)](doc)
        out_path = pathlib.Path(args.file).with_suffix(_EXTENSIONS[args.out])
        out_path.write_text(text)
        print(f"wrote {out_path}")
    else:
        print(_RENDERERS["md"][type(doc)](doc))


def _run_build(args):
    index_path = build_site(
        args.files, args.out_dir, args.include_dir, args.format, not args.no_diagrams, strict=args.strict
    )
    print(f"wrote site at {index_path}")


def _run_check(args):
    paths = [p for p in args.files if not args.only or any(fnmatch.fnmatch(p, g) for g in args.only)]
    if not paths:
        sys.exit(f"svdoc check: no file matches --only {' '.join(args.only)}")
    missing, total, errors = check_files(paths, args.include_dir)
    for path, kind, name in missing:
        print(f"{path}: undocumented {kind} {name}")
    for e in errors:
        print(f"svdoc check: {e}", file=sys.stderr)
    print(f"{len(missing)} undocumented item(s) in {len(paths)} file(s)")
    if args.coverage:
        percent = 100.0 * (total - len(missing)) / total if total else 100.0
        print(f"coverage: {percent:.1f}% ({total - len(missing)}/{total} documented)")
    if errors:
        sys.exit(2)
    if missing:
        sys.exit(1)


def _check_parser():
    ap = argparse.ArgumentParser(
        prog="svdoc check",
        description="List undocumented items without changing anything. "
        "Exit status: 0 all documented, 1 something is undocumented, 2 a file could not be parsed.",
    )
    ap.add_argument("files", nargs="+", help=".sv files to check")
    ap.add_argument(
        "--only",
        action="append",
        default=[],
        metavar="GLOB",
        help="check only the given files whose path matches (repeatable)",
    )
    ap.add_argument("--coverage", action="store_true", help="also print the percentage of documented items")
    ap.add_argument(
        "--include-dir",
        action="append",
        default=[],
        help="directory to search for `include targets not alongside the including file (repeatable)",
    )
    return ap


def _run_inject(args):
    results, errors = [], []
    try:
        docs = index_sources(args.src, args.include_dir)
        for path in args.markdown:
            try:
                text = pathlib.Path(path).read_bytes().decode("utf-8")
                results.append((path, *inject_text(text, docs, args.src, args.include_dir)))
            except ValueError as e:
                errors.append(f"{path}: {e}")
    except (ValueError, OSError, RuntimeError) as e:
        errors.append(str(e))
    if errors:  # all or nothing: never leave half the pages updated
        for e in errors:
            print(f"svdoc inject: {e}", file=sys.stderr)
        sys.exit(2)

    stale_total = 0
    for path, text, _, stale in results:
        stale_total += len(stale)
        if args.check:
            for s in stale:
                print(f"{path}: out of date: {s}")
        elif stale:
            _write_atomic(path, text.encode("utf-8"))
            print(f"updated {path}: {len(stale)} region(s)")
    regions = sum(r[2] for r in results)
    print(f"{regions} region(s) in {len(results)} file(s), {stale_total} {'out of date' if args.check else 'changed'}")
    if args.check and stale_total:
        sys.exit(1)


def _inject_parser():
    ap = argparse.ArgumentParser(
        prog="svdoc inject",
        description="Fill <!-- svdoc:begin NAME SECTION --> ... <!-- svdoc:end --> regions of Markdown files. "
        f"SECTION: {', '.join(SECTIONS)}. Exit status: 0 ok, 1 --check found a stale region, 2 error.",
    )
    ap.add_argument("markdown", nargs="+", help="Markdown files to update in place")
    ap.add_argument("--src", nargs="+", action="extend", required=True, help=".sv files the regions refer to")
    ap.add_argument("--check", action="store_true", help="write nothing; exit 1 if any region is out of date")
    ap.add_argument(
        "--include-dir",
        action="append",
        default=[],
        help="directory to search for `include targets not alongside the including file (repeatable)",
    )
    return ap


def _run_hierarchy(args):
    params = {}
    for item in args.param:
        name, eq, value = item.partition("=")
        if not eq:
            sys.exit(f"svdoc hierarchy: --param needs NAME=VALUE, got {item!r}")
        params[name] = value
    try:
        root = build_hierarchy(args.top_module, args.files, args.include_dir, params, args.define, args.exclude)
    except (ValueError, LookupError) as e:
        sys.exit(f"svdoc hierarchy: {e}")
    text = _HIERARCHY_RENDERERS[args.format](root, max_depth=args.max_depth)
    out_path = pathlib.Path(args.out_file)
    out_path.write_text(text)
    print(f"wrote {out_path}")


def _build_parser():
    ap = argparse.ArgumentParser(prog="svdoc build")
    ap.add_argument("files", nargs="+", help=".sv files to document")
    ap.add_argument("--out-dir", required=True, help="directory to write the site into")
    ap.add_argument(
        "--format",
        choices=["html", "md"],
        default="html",
        help="site format: linked HTML pages (default) or cross-linked Markdown with an index.md",
    )
    ap.add_argument("--no-diagrams", action="store_true", help="omit embedded Mermaid diagrams from module pages")
    ap.add_argument(
        "--strict",
        action="store_true",
        help="fail on the first file that doesn't parse (default: skip it with a warning)",
    )
    ap.add_argument(
        "--include-dir",
        action="append",
        default=[],
        help="directory to search for `include targets not alongside the including file (repeatable)",
    )
    return ap


def _hierarchy_parser():
    ap = argparse.ArgumentParser(prog="svdoc hierarchy")
    ap.add_argument("top_module", help="name of the module to elaborate as the hierarchy root")
    ap.add_argument("files", nargs="+", help=".sv files needed to elaborate top_module")
    ap.add_argument("--out-file", required=True, help="path to write the diagram to")
    ap.add_argument("--format", choices=["mmd", "dot"], default="mmd", help="diagram format")
    ap.add_argument(
        "--max-depth",
        type=int,
        default=render_diagram.DEFAULT_MAX_DEPTH,
        help="collapse instances deeper than this into a placeholder node",
    )
    ap.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="GLOB",
        help="leave out instances of matching modules and everything below them (repeatable)",
    )
    ap.add_argument(
        "--param",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="override a parameter of the top module (repeatable)",
    )
    ap.add_argument(
        "--define",
        action="append",
        default=[],
        metavar="NAME[=VALUE]",
        help="define a preprocessor macro (repeatable)",
    )
    ap.add_argument(
        "--include-dir",
        action="append",
        default=[],
        help="directory to search for `include targets not alongside the including file (repeatable)",
    )
    return ap


def _single_parser():
    ap = argparse.ArgumentParser(
        prog="svdoc",
        epilog="Also available: `svdoc build <files...> --out-dir <dir>` to generate a multi-page linked HTML site.",
    )
    ap.add_argument(
        "file",
        help="path to the .sv file containing the module/interface/package to document",
    )
    ap.add_argument(
        "more_files",
        nargs="*",
        help="additional .sv files (e.g. packages it depends on) used only to "
        "resolve cross-file types -- not documented themselves",
    )
    ap.add_argument(
        "--out",
        choices=["md", "html", "mmd", "dot"],
        help="write rendered doc to a file in this format instead of printing to stdout "
        "(mmd/dot render a module symbol diagram instead of docs, modules only)",
    )
    ap.add_argument(
        "--diagrams",
        action="store_true",
        help="with --out md/html on a module, embed its Mermaid symbol diagram "
        "(`svdoc build` embeds diagrams by default, plus hierarchy)",
    )
    ap.add_argument(
        "--fix",
        action="store_true",
        help="insert ///< TODO stubs next to undocumented ports/params in place",
    )
    ap.add_argument(
        "--include-dir",
        action="append",
        default=[],
        help="directory to search for `include targets not alongside the including file (repeatable)",
    )
    return ap


def main(argv=None):
    """Entry point for the ``svdoc`` command (registered via ``pyproject.toml``).

    Two modes, dispatched on whether the first argument is the literal
    ``build`` subcommand (argparse subparsers don't mix cleanly with a
    same-position positional argument, so this is checked manually rather
    than via ``add_subparsers``):

    - ``svdoc <file.sv> [more_files...]`` — document a single module/interface/
      package, optionally resolving cross-file types against ``more_files``,
      printing Markdown to stdout or writing a single Markdown/HTML file
      (``--out``), or scaffolding missing doc comments in place (``--fix``).
    - ``svdoc build <files...> --out-dir <dir>`` — document every given file
      into a single flat multi-page HTML site (one page per construct plus
      an ``index.html``), so cross-links between pages always resolve
      correctly regardless of where the source files live on disk.

    :param argv: Argument list to parse (as :func:`sys.argv`\\ ``[1:]`` would
        appear). Defaults to ``sys.argv[1:]`` when ``None``.
    """
    if argv is None:
        argv = sys.argv[1:]

    if argv and argv[0] == "build":
        args = _build_parser().parse_args(argv[1:])
        _run_build(args)
        return

    if argv and argv[0] == "check":
        _run_check(_check_parser().parse_args(argv[1:]))
        return

    if argv and argv[0] == "inject":
        _run_inject(_inject_parser().parse_args(argv[1:]))
        return

    if argv and argv[0] == "hierarchy":
        args = _hierarchy_parser().parse_args(argv[1:])
        _run_hierarchy(args)
        return

    args = _single_parser().parse_args(argv)
    _run_single(args)


if __name__ == "__main__":
    sys.exit(main())
