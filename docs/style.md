# Style

One set of rules covers the three Open World Laws repositories: `open-world-laws`, `open-world-texts` and `open-world-audits`. The lint configuration that enforces them is the same in each. This page says what the rules are and how to run the checks.

## Run the checks

The checks run through [pre-commit](https://pre-commit.com), started with [uv](https://docs.astral.sh/uv/), so nothing has to be installed by hand.

```sh
uvx --python 3.12 pre-commit install          # once: check every commit as you make it
uvx --python 3.12 pre-commit run --all-files  # check the whole repository now
```

CI runs the same command on every pull request, and on every commit of the pull request, so a commit that passes here passes there.

## Commits

### Each commit stands on its own

- A commit makes one change, and makes all of it. Code arrives with its tests and its documentation. A schema arrives with its example and with the tests of everything that reads it. A generated file is regenerated in the commit that changes its source.
- At every commit the repository builds and every check passes. Nobody should have to read the next commit to make sense of this one, and any commit can be reverted alone.
- A fix to a commit that has not merged yet is folded into that commit, with `git commit --fixup` and `git rebase --autosquash`. Subjects that start with `fixup!`, `squash!` or `WIP` do not merge.
- A branch is brought up to date by rebasing it. Merge commits do not appear inside a pull request.
- Unrelated changes go in separate commits, and usually in separate pull requests. Moving or reformatting code is never mixed with changing what it does.

### The message

```text
type(scope): summary in the imperative, 72 characters or fewer

Why the change is needed and what it does, wrapped at 72 characters.
What it deliberately leaves out, if that is not obvious.

Signed-off-by: Your Name <you@example.org>
```

- `type` is one of `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `build`, `ci`, `chore`, `revert`.
- `scope` is optional and names the part touched: `core`, `topics`, `tools`, `ci`, `site`, `schemas`, or a cell id such as `ES:labor.minimum-wage`.
- A `!` before the colon marks a change that breaks something others rely on. The body then says what breaks.
- The summary says what the commit does, starts with a verb ("add", "fix", "remove"), and has no full stop.
- The second line is blank. Lines that hold a link, a trailer or indented output may run past 72 characters.
- Every commit carries a `Signed-off-by` line, added with `git commit -s`. It is the Developer Certificate of Origin: the person named has the right to contribute the change. The owner of the account signs, never an agent in its own name.
- Work done with a model's help says so in a trailer, such as `Assisted-by:` or `Co-Authored-By:`, naming the model.

### How pull requests merge

History on `main` is linear. A pull request made of several self-contained commits is rebased onto `main`, so each commit lands as written. A pull request that is one change, such as a cell, is squashed into one commit.

## Lean

- Lines are 100 characters or fewer. Indent with two spaces, never tabs.
- Every file opens, after its imports, with a module comment (`/-! ... -/`) that says what the file is for.
- Types, structures, inductive types and namespaces are `UpperCamelCase`. Functions and other terms are `lowerCamelCase`. Theorems are `snake_case` and say what they prove.
- Every declaration that others use has a doc comment (`/-- ... -/`).
- `sorry`, `native_decide` and new axioms are not allowed. `autoImplicit` stays off: every variable is bound where it can be seen.
- The build runs with warnings as errors (`lake build --wfail`), so Lean's own linters are part of the check.
- One idea per file. A file that needs a table of contents is two files.

## Python

- Python 3.12 or later. The tools use the standard library only, so they run anywhere without an install step; the linters are development tools and are not imported by them.
- [Ruff](https://docs.astral.sh/ruff/) formats the code and checks it. Lines are 100 characters or fewer. The rule set is in `ruff.toml`.
- Every function is fully typed, and [mypy](https://mypy-lang.org) checks it in strict mode.
- Every public module, class and function has a docstring, in the Google style.
- Tests use `unittest` from the standard library and live in a `tests` folder beside the code they test.
- Logic lives in Python, not in shell. A workflow step runs one command; anything longer is a script with tests.

## Markdown, YAML, TOML and JSON

- Markdown: one paragraph per line, with no hard wrapping. Headings are in sentence case, lists use `-`, and code blocks are fenced and name their language.
- YAML and TOML: two-space indentation. TOML is formatted by taplo.
- JSON: two-space indentation, UTF-8, a line break at the end. Keys are `snake_case`.
- A date is `YYYY-MM-DD`. A time is RFC 3339 in UTC with a `Z`, to the second: `2026-12-09T14:03:00Z`.
- A hash is SHA-256 as 64 lowercase hexadecimal characters, in a field whose name ends in `_sha256`. A git commit is its full 40 characters.
- A schema is JSON Schema, draft 2020-12, in a file named `<name>.schema.json`, and every schema has at least one example that the checks validate against it.

## GitHub workflows

- Every third-party action is pinned to a full commit hash, with the version in a comment beside it.
- Every workflow declares its permissions, and starts from none.
- `actionlint` and `zizmor` check every workflow.

## Text files in general

UTF-8, LF line endings, a line break at the end of the file, no whitespace at the end of a line. `.editorconfig` tells editors the same.
