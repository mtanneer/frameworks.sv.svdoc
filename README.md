# [svdoc](https://github.com/mtanneer/frameworks.sv.svdoc)

[![CI](https://github.com/mtanneer/frameworks.sv.svdoc/actions/workflows/ci.yml/badge.svg)](https://github.com/mtanneer/frameworks.sv.svdoc/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/svdoc)](https://pypi.org/project/svdoc/)
[![Python](https://img.shields.io/pypi/pyversions/svdoc)](https://pypi.org/project/svdoc/)
[![License](https://img.shields.io/github/license/mtanneer/frameworks.sv.svdoc)](LICENSE)

A pydoc-style documentation generator for SystemVerilog RTL, built on
[`pyslang`](https://pypi.org/project/pyslang/) (Python bindings for the
`slang` SystemVerilog compiler).

Extracts Doxygen-style doc comments (`/** @brief ... */`, `///< ...`) from
modules, interfaces, and packages, and renders clean Markdown or HTML
documentation — no manual editing required.

## What it documents today

- **Modules** — name, parameters, ports, doc comments
- **Interfaces** — parameters, ports, signals, modports
- **Packages** — typedefs (enums, packed structs, aliases), functions, tasks
- **Classes** — standalone or inside a package: base class, parameters,
  properties, methods (incl. `extern`/`virtual`/`static`)
- **Cross-file type resolution** — a module's port typed from a package in
  another file resolves to its fully-qualified `package::type` name

- **Diagrams** — Mermaid module symbol and instance-hierarchy diagrams,
  embedded in module pages by `svdoc build` (opt out with `--no-diagrams`);
  HTML pages load Mermaid from a pinned jsDelivr CDN script and fall back to
  the readable Mermaid source offline

Not yet supported: UVM-specific constructs.

## Install

```
pip install svdoc
```

## Usage

```
# print Markdown to stdout
svdoc my_module.sv

# write a .md or .html file instead
svdoc my_module.sv --out md
svdoc my_module.sv --out html

# resolve cross-file types (e.g. a module using a package's enum/struct)
svdoc my_module.sv my_package.sv --out html

# auto-scaffold missing doc comments in place (like `ruff --fix`);
# covers module/interface headers, interface bodies, and packages
# (typedefs, enum values, struct fields, functions/tasks and their args)
svdoc my_module.sv --fix
# (--include-dir works with --fix too, for `include targets outside the file's directory)

# CI gate: list everything without a doc comment, change nothing
# (exit 1 if anything is undocumented, 2 if a file does not parse; TODO stubs
# count as undocumented)
svdoc check src/*.sv --include-dir include --coverage
svdoc check src/*.sv --only 'src/core/*'   # check just the matching paths

# keep hand-written Markdown in step with the RTL (see "Generated sections")
svdoc inject README.md docs/*.md --src src/*.sv --include-dir include
svdoc inject README.md docs/*.md --src src/*.sv --include-dir include --check  # CI

# build a full linked HTML site from many files (any directory layout)
svdoc build my_module.sv my_interface.sv my_package.sv --out-dir site/

# same, but Markdown pages with relative links (GitHub, Obsidian) and an
# index.md grouped by source folder
svdoc build my_module.sv my_interface.sv my_package.sv --out-dir site/ --format md

# build embeds Mermaid diagrams in module pages by default; opt out with
svdoc build my_module.sv my_interface.sv --out-dir site/ --no-diagrams

# files that don't parse (or have no module/interface/package/class) are skipped
# with a warning, as are constructs whose name is already taken by an earlier
# file (pages are named after the construct); fail instead with
svdoc build src/*.sv --out-dir site/ --strict

# block diagram of one configuration: override top parameters, set macros,
# leave out modules (and everything below them)
svdoc hierarchy top src/*.sv --out-file top.mmd \
    --param CFG=my_pkg::CFG_BIG --define SYNTHESIS --exclude '*_dbg' --max-depth 2

# single file: embed the module symbol diagram too
svdoc my_module.sv --out md --diagrams
```

## Generated sections

`svdoc inject` rewrites only what sits between a pair of HTML comment markers,
so the rest of a page stays yours:

```markdown
## Ports

<!-- svdoc:begin fifo ports -->
<!-- svdoc:end -->
```

The begin marker names a construct (from the `--src` files) and a section:

| Section | Content | Works on |
|---|---|---|
| `ports` | port table | module, interface |
| `params` | parameter table | module, interface, class |
| `symbol` | Mermaid box with its ports | module |
| `hierarchy` | Mermaid instance tree | module (`--src` must hold everything it instantiates) |

A `hierarchy` marker also takes the diagram options as `key=value` words
(no spaces inside a value), repeatable except `max-depth`:

```markdown
<!-- svdoc:begin top hierarchy max-depth=2 exclude=*_dbg param=CFG=my_pkg::CFG_BIG define=SYNTHESIS -->
<!-- svdoc:end -->
```

An enum-typed parameter needs the enum name (`my_pkg::CFG_BIG`), not its number.

Markers inside fenced code blocks are ignored. `--check` writes nothing and
exits 1 when a region is out of date. A bad marker or unknown name exits 2
and no file is written.

## Example output

Given a small FIFO module ([`spike/example.sv`](spike/example.sv)), `svdoc`
generates Markdown and HTML docs — see the
[example output](https://mtanneer.github.io/frameworks.sv.svdoc/example.html)
on the published docs site.

## Doc comment convention

Doxygen-style, both forms supported:

```systemverilog
/**
 * @brief A simple synchronous FIFO.
 */
module fifo #(
    parameter int DEPTH = 16  ///< Number of entries in the FIFO
) (
    input logic clk  ///< Clock
);
```

### Long descriptions

A comment at the very top of a file is shown on the page of the first
construct in it, so how-it-works text can live next to the code:

```systemverilog
/*
  fifo.sv

  ## How it works

  The read pointer chases the write pointer.
*/

import my_pkg::*;

/** @brief A simple synchronous FIFO. */
module fifo;
```

Write it in Markdown (Markdown pages keep it as written; HTML pages show it as
plain preformatted text). A comment sitting directly above the `module`,
`interface`, `package` or `class` keyword is that construct's doc comment
instead. The filename line, `@file`, ruler lines and paragraphs containing
`Copyright` or `SPDX-` are left out.

## Development

```
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,docs]"
python -m pytest
git config core.hooksPath scripts/hooks  # runs `ruff format` on commit
```

## Contributing

See `CONTRIBUTING.md`.

## Changelog

See `CHANGELOG.md`.

## License

MIT — see `LICENSE`.
