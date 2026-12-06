# neoc modules: design and rationale

The behaviour is specified in [`features/`](features). This document explains why it is that behaviour: what other
ecosystems do well and badly, the choices made here, and the open questions the reference implementation turned up.

## 1. What other package managers teach

| Ecosystem | Worth copying | Painful, so avoided here |
|---|---|---|
| **Lua / LuaRocks** | `package.path` / `package.cpath` templates: a module is found by trying `?` patterns, so a folder of files *is* a module set. Simple, and every Lua developer knows it. | No lock by default, C modules compiled on the user's machine at install time (a compiler and headers everywhere), trees per Lua version that are easy to mix up. |
| **npm** | One command adds a dependency and its whole tree. | Flat global names (typosquatting, dependency confusion). Install scripts run arbitrary code. Hoisting lets code require things it never declared ("phantom dependencies"), and `node_modules` copies everything into every project. |
| **pnpm** | One content-addressed store shared by every project. | Symlink farms that some tools and filesystems handle badly. |
| **Yarn Plug'n'Play** | No `node_modules` at all: the resolver reads a map of who-gets-what. | Tools that expect files on disk (editors, bundlers) need shims. |
| **Cargo** | Semver ranges with a safe default (`1.2` means `^1.2`). Compatible versions unify, incompatible majors coexist. A lockfile, and yanked versions still usable from an existing lock. | `build.rs` runs code at build time, so native code is built on the user's machine. |
| **Go modules** | Module identity is a URL (no registry to squat). Mirrors (`GOPROXY`) and checksums (`go.sum`) separate *where bytes come from* from *what they must be*. | Minimal version selection needs every old version to be usable, which prebuilt native code breaks. Major versions live in import paths (`/v2`), so upgrading means editing code. |
| **pip / uv** | Prebuilt binaries tagged by platform (wheels, manylinux). uv's lockfile covers every platform at once. | Source packages that build at install. Historically no lockfile. |
| **Bundler** | A lockfile everyone commits. | A lock records only the platforms someone remembered to add. |
| **Deno** | Permissions as a first-class idea. URLs as identity. | URLs scattered through source code led to version sprawl, and then to import maps, `deno.json` and a registry to tame it. |

## 2. The middle path for neoc

Each choice takes the workable part of one of the above and leaves out the painful part:

1. **Identity is a full URI, written only in `neoc.toml`** (Go, Deno). `github:` and `gitlab:` sources read
   Releases, `https:` points at a folder of release files, and `file:` is local and live. There are no bare names
   until there is a catalogue, so no name can be squatted or confused. URIs never appear in code: code requires by
   name, as in Lua.
2. **The require name is the name the module exports** (`luaopen_<name>`), and it is the dependency's key in
   `neoc.toml`. Lua's own rule decides the name, so there is nothing to alias and nothing to get out of step.
3. **Prebuilt binaries only, tagged by platform and module ABI** (wheels). Nothing is compiled or run at install
   time. A release can carry builds for several neoc versions.
4. **Cargo's resolution rule.** Compatible ranges share one version; incompatible ones get a copy each, and each
   requirer gets its own. The solver picks the newest version that fits, preferring what the lockfile already has.
   Not minimal version selection: every neoc release that changes the module ABI makes old builds unloadable, so
   "the minimum version" is often one with no build for this neoc.
5. **A lockfile that covers every platform** (uv). It also records the tag, the commit (a moved tag is noticed) and
   every build's checksum, and is enough on its own to rebuild the tree with no network access.
6. **One content-addressed store, and no per-project folder and no symlinks** (pnpm's store, Yarn PnP's map).
   `require` reads the tree from the lockfile.
7. **`require` is Lua's, with the tree as one more searcher in front.** The order is built-ins, then the caller's
   dependencies, then `package.path`, `package.cpath` and the all-in-one searcher, exactly as in Lua. Each
   dependency is a folder searched like a template whose `?` is the rest of the name. Without a project, or for a
   folder of modules, it is plain Lua. That one rule serves the game developer filling `package.cpath` and the web
   developer with a dependency tree.
8. **Mirrors change where bytes come from, never what they are** (`GOPROXY` plus `go.sum`). Identity, permissions and
   the lockfile are unchanged; a mismatched checksum is a hard error, and there is no silent fallback.
9. **Permissions are bound to sources** (Deno, tightened). `neoc add` asks once about every native module it brings
   in. The grant records the source, so pointing a name at different code asks again.
10. **A shipped app carries its frozen tree.** `compile` (one platform, offline) and `bundle` (every platform, fetched
    and checked, or `--vendor` for offline) run with no `neoc.toml`. A folder install is the Lua-native way out of
    a project, and `init --from` is the way back in.

## 3. Decisions, and the scenarios that hold them

| Decision | Where it is specified |
|---|---|
| Full URIs only. Six forms, a closed list, one canonical spelling per place. | `sources.feature` |
| Cargo range syntax and semantics, including prereleases, matched as Rust's `semver` 1.0 matches them: each comparator compares a version with the parts written, so no comparator lets a prerelease past another's major. Parsing follows the same crate: an ASCII space may stand around a comparator and after its operator and nowhere else (`1 2` and `> = 1` are refused), a whole-version wildcard (`*`) must be the whole range, nothing follows a wildcard, numbers are ASCII digits that fit in 64 bits, and at most 32 comparators. One deliberate difference: an operator with a wildcard (`>=1.*`) is refused with the Cargo spelling, where Rust accepts it | `version-ranges.feature` |
| `add` grants permission after one prompt listing every native module, with who needs it | `add-a-module.feature`, `permissions.feature` |
| Compatible ranges unify, incompatible ones coexist, each module gets its own | `shared-dependencies.feature` |
| Anything installed can be required; two installed versions and no declaration is an error | `shared-dependencies.feature` |
| Lua search order, hyphen rule, all-in-one searcher, dotted names; a module owns its name | `require.feature` |
| `run` resolves again when `neoc.toml` changed, keeping locked versions; `--locked` refuses instead | `lockfile.feature` |
| `neoc.toml` is edited in place by a TOML-aware editor (tomlkit here, `toml_edit` in the Rust port), keeping the comments, order and key spelling of everything it does not change (a replaced `allow` array loses comments written inside it); each edit is parsed again and must say exactly what was meant before it is saved | `add-a-module.feature`, `update-and-remove.feature` |
| `neoc.lock` is checked whole when read (every table's fields and types, every key, resolved package, dependency and permission value, every dependency resolved) and written under a temporary name, then renamed | `lockfile.feature` |
| Releases found by `v*` and `<module>-v*` tags; broken releases skipped with a note; yanking. `neoc add` and `neoc module install` offer only the modules of releases the solver can use, and a source with none says so | `publishing.feature`, `add-a-module.feature` |
| Builds chosen by platform and module ABI | `platforms.feature` |
| Mirrors, and checksums on every download; a locked package keeps its recorded commit and checksums through every other change, a release that moved or was rebuilt is refused until `neoc update <name>` accepts it, and fetching a locked build checks its tag still points at the locked commit | `mirrors-and-integrity.feature` |
| `file:` modules are live; a published module cannot depend on a path. `neoc.lock` writes a local module's folder relative to the folder `neoc.lock` is in (`file:tools`, in `source`, `key`, `resolved`, `grants`, `path` and its builds' `file` and `url`), so a project moves or is checked out elsewhere with its local modules; an absolute path from an earlier lock is still read. The format number stays 1 on purpose: nothing has shipped that reads it, and this neoc reads both forms. A local dependency whose folder no longer matches `neoc.toml` makes the lock out of date, and so does a local module whose own dependencies no longer match what the lock resolved for it (one added or dropped, another source, or a range its locked version no longer meets) or whose folder has gone, or whose library has gone; a local Luau module that no longer loads (its `init.luau` or name gone) is refused by name, but only when nothing else changed, so a broken module nothing needs any more never blocks resolving; neoc then resolves again (finding a renamed library; a library gone with nothing in its place is refused by name, never reported as loaded), keeping locked versions, and `--locked` refuses. No lock field is added: the lock already records what each dependency resolved to | `local-modules.feature` |
| Folder installs: one version per name, never overwrite or replace a file neoc did not install (whatever its name), sidecar files. A Luau module's folder is neoc's as a whole and holds only the module's Luau files (a local module's too, so nothing else from its folder, and nothing its lock leaves out); installing again replaces a library that is missing, changed or a link, and replaces a Luau module's whole folder when any of its Luau files is, and removes what the new version no longer has. A missing sidecar file is not put back: installing again refuses, because without it the files are not neoc's | `folders.feature` |
| `compile` and `bundle` freeze the tree, taking local modules as they are on disk; they build beside the output and replace only an app neoc made (nothing in it but `neoc-app.toml`, `neoc.lock` and `lib/`), never through a link, once the new one is complete; what neoc writes gets ordinary permissions | `shipping.feature` |
| Names and paths from an index, `neoc.lock` or a folder note must stay inside where neoc writes them, and may not use `.complete` (the store's mark of a finished folder, in any letter case) as a part; a local module's files under such a folder are left out, while a link in a local module (to a file or a folder, or dangling) and a Luau file whose name holds `:` or `\` are refused, never followed or silently dropped; a local module's `manifest.json` and `neoc.toml`, and a folder note, are checked whole (every field neoc reads, and its type) and refused as damaged rather than crashed on; a release that breaks this is skipped with a note, a file that breaks it is damaged; deleting never follows a link. An error, including a mistyped command line, never prints the credentials or query string of a source or a mirror: a refused source is masked (everything after its scheme up to its last `@`, and its query string, become `***`) and the refusal is worked out again from the masked text, so its message can quote nothing that was hidden; this holds for a source typed on the command line, written in `neoc.toml` or a mirror table, or declared by a release or a local module. As a last guard, every line neoc prints (errors, notes, `neoc list`, questions) has each word that may be a source masked: one that starts like a remote source, has a `:` before an `@`, or has a query string, unless it is a source neoc accepts, so a source used as a dependency's name, given as `--option=value` or written into `neoc.lock` is masked too; a `neoc.lock` with a source neoc does not accept, other than a local `file:` path, is damaged. A source neoc accepts, or an address whose `@` can only be in its path (its host part a real host name, no `@` after `#`, no `?`), is printed as it is and refused for what is really wrong with it, and a module name such as `simd_json@0.1.5` and a `file:` path holding `@` print as they are; a non-`file:` path with a `:` before an `@` (such as a Windows path) is masked, which costs only detail; a mistyped command line masks every word that may carry a secret. A host neoc cannot read or port 0 is refused. A file neoc reads that is not UTF-8 text, is nested too deeply, is a folder, or is a link to something other than a file, such as a device (`neoc.toml`, `neoc.lock`, `config.toml`, a local module's `neoc.toml`, `manifest.json` or native library, a folder note, a shipped app's `neoc-app.toml`), is refused as unreadable or damaged, or skipped where neoc looks for it but needs none; a shipped app without `neoc.lock` is refused; anything else the system refuses is reported as its error, never a traceback; a forge's shorthand stands for its public server only at the default port | `untrusted-input.feature`, `sources.feature`, `mirrors-and-integrity.feature` |

## 4. Open questions found while building this

1. **Lua's hyphen rule differs between versions.** neoc, like Lua 5.1 and 5.2, drops everything *up to* the first
   hyphen (`v2-json` calls `luaopen_json`). A lua-l thread describes later Lua versions treating the hyphen as
   marking a version *suffix* instead (`json-v2`). Confirm which neoc means to follow before modules start relying
   on it.
2. **`package.loaded` with two versions.** Two copies of `simd_json` can be loaded, so the cache has to be keyed by
   file and entry point, not by name. Decide what `package.loaded["simd_json"]` shows: the spec assumes the version
   the project's own code gets.
3. **Release assets can be replaced.** neoc's `native-module-release.yml` uploads with `--clobber`. A rebuilt asset
   breaks every lockfile that recorded the old checksum (`mirrors-and-integrity.feature`). Consider refusing to
   overwrite an asset of a published release, and publishing a new version instead.
4. **Yanking on GitHub.** The spec has yanked versions (skipped for new resolution, still installable from a lock),
   but GitHub Releases have no yank flag. Options: a `yanked` field in a re-uploaded `neoc-release.json`, the
   release's prerelease flag, or deletion (which breaks locks for anyone who does not have the build in their store or
   a mirror).
5. **The release index needs two additions:** each module's `dependencies`, and builds for more than one neoc ABI in
   one release, with the neoc version in asset names. Both are assumed by this spec.
6. **Editor support.** With no per-project folder, luau-lsp needs to be pointed at the store. Something like
   `neoc why --paths` or generated `.luaurc` aliases is a separate story.
7. **Windows** is out of scope, because mlua's module mode does not support Luau there. The library extension rule
   (`.dylib` on macOS, otherwise `.so`) will need a `.dll` case if that changes.
8. **Resolution budget.** The solver backtracks and gives up after `NEOC_RESOLVE_LIMIT` combinations, with advice.
   PubGrub would explain conflicts better in large trees; the error-reporting rule here (report the deepest failure,
   the first of equals) was enough for every scenario.

## 5. Edge cases the reference implementation caught

These came up while making the spec pass, and each is now a scenario:

- A module requiring **its own submodule** while two versions of it are installed must resolve to itself, not report
  an ambiguity.
- When two failures go equally deep, reporting the **later** one blamed a side effect of backtracking (an
  "incompatible ranges" error) instead of the real cause (a missing module). The first is reported.
- A permission must survive a **source change** in the lockfile, so the error can say "allowed from X, but this
  comes from Y" rather than a vague "no recorded source".
- A prompt has to come **after** the lines it asks about (output is printed as it happens).
- Removing the last dependency removes the **empty `[dependencies]` table**.
- A neoc.toml `allow` array **written over several lines** must survive an edit.
- Two semicolons in `LUA_CPATH` with **no default** must not create an empty template that matches everything.
- An interrupted fetch must never leave a **half-written folder** in the store that later counts as installed.
