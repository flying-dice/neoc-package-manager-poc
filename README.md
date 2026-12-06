# neoc module resolution: reference implementation and executable spec

How neoc finds, installs and loads modules: full-URI sources, a lockfile, a shared store, and `require` that works
exactly like Lua's `package.path` / `package.cpath`, with the project's dependency tree searched first.

- **[`features/`](features) is the specification.** 361 scenarios in 15 files, one per need. Where this README and a
  feature disagree, the feature is right, because it runs.
- [`neoc_resolver/`](neoc_resolver) is a Python reference implementation. It exists to make the spec executable
  and to find the edge cases. It is not meant to ship.
- [`SPEC.md`](SPEC.md) explains the design: what other package managers do well and badly, the choices made here and
  why, and the open questions this work turned up.

## Run the spec

```sh
pip install behave coverage tomlkit   # behave 1.3.3, coverage 7, tomlkit 0.15.3; Python 3.11+
./spec.sh                      # every scenario, then line coverage through the features (100%)
./spec.sh features/require.feature
PYTHON=python3.11 ./spec.sh   # under another interpreter
```

CI (`.github/workflows/spec.yml`) runs `./spec.sh` on every push and pull request under Python 3.11 and 3.13, and
fails on any failed or undefined step or below 100% line coverage.

The neoc under test is handed in as `SPEC_NEOC`, the command that runs it. `spec.sh` sets it to the reference
implementation under coverage. To run the spec without coverage: `SPEC_NEOC="python3 -m neoc_resolver" behave`.

## The surface the spec drives

```sh
neoc add <source> [--module NAME] [--yes]     # add a module, confirm its native code once
neoc remove <name>
neoc update [name...] [--yes]
neoc install [--locked]                       # what `neoc run` does before running
neoc list [--tree]
neoc why <name>
neoc module install <source> --into <folder>  # no project: a folder you put on package.cpath
neoc module list <folder>
neoc init --from <folder>                     # turn such a folder into a project
neoc compile --target <triple> --out <dir>    # one platform, everything inside
neoc bundle --out <dir> [--vendor]            # every platform
neoc require <name> [--from <module>] [--allow a,b] [--app <dir>] [--locked]
```

`neoc require` stands in for a script calling `require(name)`, because the reference has no Luau VM. It prints the
file that would be loaded and its entry point, or the error the script would get.

Test seams, all environment variables: `NEOC_WORLD` (a JSON file describing what remote sources publish),
`NEOC_HOME` (store and user config), `NEOC_VERSION` and `NEOC_TARGET` (which neoc, on which platform),
`NEOC_LOG` (every read and download is appended to this file), `NEOC_RESOLVE_LIMIT` (how many combinations the solver
tries before giving up).

## Porting the spec to cucumber-rs

The `.feature` files are written in neoc's terms (commands, `neoc.toml`, what `require` loads), never in Python's,
so they move to `tests/spec.rs` unchanged. What the Rust steps need:

| Gherkin | Rust step |
|---|---|
| `Given github:… publishes` (table) | Write the releases and their `neoc-release.json` into a local HTTP server, and point neoc at it. The cleanest seam is the mirror feature itself: a mirror for `github:` / `gitlab:` / the test hosts, so neoc's real code path is used. |
| `When I run "neoc …"` | Run the real `neoc` binary (`SPEC_NEOC`), with `NEOC_HOME` set to a scratch folder |
| `When the project's code requires "x"` | Run a one-line Luau script, `print(require("x"))`, through `neoc run`, and report which file and entry point it loaded (a debug flag, or `neoc why --require x`) |
| `Then nothing was downloaded` | Count requests on the local server |

Run cucumber-rs with `fail_on_skipped()`, so an undefined step fails, as behave's does.
