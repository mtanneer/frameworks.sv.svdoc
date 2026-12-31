Stability and conventions (1.0)
===============================

From 1.0.0, ``svdoc`` follows `semantic versioning <https://semver.org>`_
for the surface listed under *Stable* below. Anything not listed is internal
and may change in any release.

Stable
------

* **CLI**: the commands ``svdoc <file>``, ``svdoc build``, ``svdoc hierarchy``,
  ``svdoc check``, ``svdoc inject``
  and their documented flags (``--out``, ``--fix``, ``--diagrams``,
  ``--include-dir``, ``--out-dir``, ``--format``, ``--no-diagrams``,
  ``--strict``, ``--out-file``, ``--max-depth``, ``--only``, ``--coverage``,
  ``--src``, ``--check``, ``--exclude``, ``--param``, ``--define``). Exit status: non-zero on error; ``check`` exits 1
  for undocumented items, ``inject --check`` exits 1 for stale regions, and
  both exit 2 when a file does not parse.
* **Markdown markers**: ``<!-- svdoc:begin NAME SECTION -->`` /
  ``<!-- svdoc:end -->`` and the section names ``ports``, ``params``,
  ``symbol``, ``hierarchy``; on ``hierarchy`` the options ``max-depth=``,
  ``exclude=``, ``param=`` and ``define=``.
* **Python API** (documented in :doc:`api`): ``parse_module``,
  ``parse_interface``, ``parse_package``, ``parse_class``, ``parse_file``,
  ``resolve_types``, ``build_hierarchy``, ``fix_file``, ``build_site``, the
  ``render*`` functions in ``svdoc.render_md`` / ``svdoc.render_html`` /
  ``svdoc.render_diagram``, and their documented parameters.
* **IR** (``svdoc.ir``): the dataclasses and their existing fields. In 1.x
  fields are only *added* (always with a default) -- never removed, renamed
  or retyped.

Not covered
-----------

* Names starting with ``_`` and anything not documented in :doc:`api`.
* The exact markup of generated output: HTML structure, CSS, element ids
  other than the documented ``page.html#member`` anchors, Markdown
  whitespace, Mermaid/dot text. Output may be refined in minor releases.
* The pinned Mermaid CDN version embedded in HTML pages.
* ``pyslang`` objects. ``svdoc`` pins a compatible ``pyslang`` range; the IR
  deliberately holds only plain strings and dataclasses.

Doc-comment convention (final)
------------------------------

Doxygen-style, verified against pyslang trivia:

* Leading block ``/** @brief ... @param x ... */`` above a module, interface,
  package, class, typedef, modport or subroutine.
* Trailing ``///< text`` after a port, parameter, signal, enum value, struct
  field, class property or subroutine argument.
* A comment at the top of a file that is not directly above a declaration is
  the long description (Markdown) of the file's first construct.

Visibility rule (final)
-----------------------

Everything is documented: every port, parameter and member appears in the
output whether or not it has a doc comment. There is no opt-in or opt-out
marker. ``svdoc --fix`` scaffolds ``TODO`` stubs for the gaps, so
undocumented items are easy to find and fill.
