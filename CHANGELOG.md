# Changelog

All notable changes to this project are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [1.5.0] - 2026-12-31

### Added
- The comment at the top of a source file appears on the first construct's
  page as its long description, Markdown kept; new `description` field on
  `ModuleDoc`, `InterfaceDoc`, `PackageDoc` and `ClassDoc` (#50)

## [1.4.0] - 2026-12-31

### Added
- `svdoc hierarchy --exclude GLOB` leaves out matching modules and their
  subtrees; `--param NAME=VALUE` and `--define NAME[=VALUE]` elaborate the top
  in one configuration. Same as `exclude=`, `param=`, `define=` and
  `max-depth=` on an `inject` hierarchy marker, and as new `params`,
  `defines`, `exclude` arguments of `build_hierarchy` (#49)

### Fixed
- `svdoc hierarchy` prints an error message instead of a traceback for a
  parse error or unknown top module

## [1.3.0] - 2026-12-31

### Changed
- `build --format md`: `index.md` uses relative Markdown links instead of
  `[[wikilinks]]` (which GitHub does not render) and is grouped by source
  folder (#48)
- Markdown output no longer prints `@brief`; `@param` lines become a list and
  `@return` becomes "Returns:"

### Fixed
- A `|` or line break in a description or default no longer breaks a Markdown
  table; a missing default is an empty cell instead of two backticks

## [1.2.0] - 2026-12-31

### Added
- `svdoc inject <md files...> --src <sv files...>`: fills
  `<!-- svdoc:begin NAME SECTION -->` regions of hand-written Markdown with a
  ports or parameters table, or a symbol or hierarchy diagram. `--check`
  writes nothing and exits 1 when a region is out of date (#47)

## [1.1.0] - 2026-12-31

### Added
- `svdoc check <files...>`: read-only list of every construct, port, parameter,
  signal, modport, typedef member, subroutine, argument and class property
  without a doc comment; exits 1 if any, 2 if a file does not parse.
  `--only GLOB` limits the paths, `--coverage` prints the documented
  percentage (#46)
- Interface nets (`wire w;`) are now listed with the signals

### Fixed
- A comment on the line *after* an item (e.g. a section banner) is no longer
  taken as that item's trailing doc
- A typedef, modport or other construct no longer takes the previous item's
  `///<` comment as its own doc
- Every name in `logic a, b;`, struct fields and `parameter A = 1, B = 2` is
  documented, not just the first; `modport a(...), b(...);` keeps both

## [1.0.0] - 2026-11-15

First stable release. The public CLI, Python API and IR schema are now
covered by semantic versioning -- see `docs/stability.rst`. The
`Development Status` classifier moves from Alpha to Production/Stable (#30).

### Added
- `docs/stability.rst`: the 1.0 stable surface (CLI, Python API, IR), what is
  not covered, the final doc-comment convention and the "document everything"
  visibility rule; deprecation policy in `CONTRIBUTING.md`; `build_hierarchy`
  and `svdoc.render_diagram` added to the API reference (#27)

## [0.6.0] - 2026-11-15

### Added
- Diagrams embedded in doc pages: `svdoc build` adds a Mermaid module symbol
  diagram and, for modules with instances, a hierarchy diagram to module pages
  (md: fenced `mermaid` blocks; html: `<pre class="mermaid">` + pinned
  Mermaid 11.4.1 CDN script). Opt out with `--no-diagrams`; `svdoc file.sv
  --out md|html --diagrams` embeds the symbol diagram (#24)
- Markdown output cross-links: package/interface-typed ports and parameters
  render as relative links (`[pkg::type](pkg.md#type)`), and
  `svdoc build --format md` writes a flat site of `.md` pages plus an
  `index.md` of `[[wikilinks]]` (#26)
- Classes: `ClassDoc`/`ClassProperty` IR, `parse_class`, standalone class files and
  classes inside packages (base class, parameters, properties, methods incl.
  `extern` prototypes), Markdown/HTML renderers and `build` index entries (#25)
- `scripts/corpus_smoke.py` / `make corpus-smoke DIR=...`: repeatable smoke run over a
  directory of real-world `.sv` files (parse, render, `--fix` on temp copies). Not in CI (#28)

### Fixed
- `svdoc build` no longer aborts on the first file that fails to parse or has
  no module/interface/package/class (e.g. program-only files): it skips the
  file with a warning. `--strict` restores fail-fast (#28)
- `svdoc build` no longer silently overwrites a page when two files define a
  construct with the same name (e.g. `prim_generic` in two directories): the
  first wins, later ones are skipped with a warning naming both files (#28)
- Found running against lowRISC ibex, OpenTitan, PULP common_cells and axi (#28):
- Warning-severity diagnostics (e.g. `IgnoredMacroPaste` from assertion macros) no longer
  reject a file; only errors do
- Files with no module/interface/package (program-only, bind-only, `ifdef`'d out)
  raise a clear `ValueError` instead of leaking `StopIteration`
- `--fix` no longer splices macro- or `include`-expanded members' offsets into the wrong
  place (corrupted OpenTitan `*_cov_if.sv`; the post-fix parse check refused the write)
- `--fix` accepts `--include-dir` and resolves `include` relative to the file on its
  safety re-parse
- Class properties declared with several declarators (`int a, b;`) no longer crash
  (comma-token interleaving)
- Parse-error messages show file:line:col and a source excerpt instead of
  `<pyslang.Diagnostic object at 0x...>`

## [0.5.0] - 2026-11-15

### Added
- `--fix` now scaffolds packages: undocumented typedefs (enum/struct/alias)
  get a `/** @brief TODO */` stub, enum values, struct fields and
  function/task arguments get `///< TODO`, and functions/tasks get a
  `@brief` stub (#29)

## [0.4.1] - 2026-11-14

### Fixed
- `--fix` corrupted files containing non-ASCII characters (e.g. `──` in header
  comments): pyslang byte offsets were used to index a `str`, so stubs landed
  mid-token. Now splices bytes (#32)
- `--fix` stub on the last port/parameter swallowed a closing `)`/`)(` on the
  same line; the line is now broken after the stub (#32)
- `--fix` preserves CRLF line endings

### Changed
- `--fix` re-parses its output and aborts without writing if it would
  introduce parse errors; writes are atomic (temp file + rename)

## [0.4.0] - 2026-11-07

### Changed
- **Breaking:** requires Python >=3.11 (3.9 and 3.10 are EOL; pyslang 12 needs >=3.11)
- CI tests 3.11-3.14

### Added
- Tag-driven release: pushing `vX.Y.Z` publishes to PyPI via trusted publishing and creates the GitHub release

## [0.3.0] - 2026-07-12

### Added
- Block diagram rendering (Phase 4): module symbol view (single-module box +
  ports) and hierarchical instance-tree diagrams, both as Mermaid flowchart
  and Graphviz dot text, with depth-collapsing for large hierarchies
  - `svdoc file.sv --out mmd|dot` — module symbol diagram
  - `svdoc hierarchy <top_module> <files...> --out-file X --format mmd|dot
    --max-depth N` — hierarchical block diagram
- CI: secret-scan (gitleaks) gates a pytest run with coverage floor
- `` `include`` resolution across directories (`--include-dir`), closing the
  last Phase 2 multi-file gap
- `--fix` now scaffolds interface body gaps (signals/modports), not just
  headers

### Known limitations
- Hierarchy diagrams render interface instances as their own nodes rather
  than collapsing them into labeled modport connections between real module
  blocks (tracked in #6)
- No diagram embedding into Markdown/HTML doc pages yet
- Classes/UVM not parsed

## [0.2.0] - 2026-07-11

### Added
- Instance hierarchy IR: `build_hierarchy(module_name, paths)` elaborates a
  module as top and walks the real instance tree, resolving per-instance
  parameter overrides (post `#(...)` override) and port connection
  expressions
- `generate`-block instance arrays expand into distinct hierarchical paths
  (e.g. `top.g[0].u_leaf2`, `top.g[1].u_leaf2`) rather than collapsing

### Known limitations
- No block diagram rendering yet from the instance hierarchy (planned,
  Phase 4)
- Classes/UVM not parsed
- Multi-file resolution covers a module + the packages/interfaces it
  directly depends on, not full `` `include`` resolution

## [0.1.0] - 2026-07-12

Initial release.

### Added
- Doc extraction for modules, interfaces (ports, signals, modports), and
  packages (typedefs, enums, structs, functions, tasks)
- Doxygen-style doc comment parsing (`/** @brief ... */`, `///< ...`)
- Markdown and HTML renderers (`svdoc file.sv --out md|html`)
- Cross-file type resolution — package- and interface-typed ports resolve
  and cross-link to their definitions
- Inline modport preview in HTML output
- `svdoc build` — generates a full linked multi-page HTML site from any
  number of files, regardless of source directory layout
- `svdoc --fix` — auto-scaffolds missing doc comments in place

### Known limitations
- Classes/UVM not parsed
- No instantiation hierarchy or block diagrams (planned, Phase 3/4)
- Multi-file resolution covers a module + the packages/interfaces it
  directly depends on, not full `` `include`` resolution
