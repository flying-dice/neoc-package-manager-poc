# neoc packages: design and rationale

The behaviour is specified in [`features/`](features). The people it serves and what they need are in
[`STORIES.md`](STORIES.md). This document explains why the behaviour is what it is: the walls it is built against,
the choices made, what was learned from other toolchains, and what is still open.

## 1. Walls

These are fixed. An argument that needs one broken is out of order.

1. **Luau's patterns trump Lua 5.x.** Where Luau has an established pattern, neoc follows it. Lua 5.x applies only
   where Luau is silent, which today means native modules (`luaopen_<name>`).
2. **Runtimes are walls; community toolchains are lessons.** What Luau and the runtimes built on it have converged
   on (Roblox, Lune, Lute, Zune, the `luau` CLI, game engines that embed Luau) is accommodated as it is. luau-lsp,
   StyLua, selene, darklua, Rojo, Wally and Pesde are studied and replaced, and their designs can be broken.
3. **Toolchain first.** Someone on another Luau runtime can use neoc's package manager without neoc's runtime.
   Everything an install produces resolves under Luau's own require.
4. **neoc's own facts.** Every module is denied until granted. Native code is prebuilt, and its ABI string must match
   exactly. Running never touches the network. The CLI and NeoCloud share loading and packaging.

## 2. How Luau resolves a require

Read from Luau's source (`Require/include/Luau/Require.h`, `Require/src/RequireNavigator.cpp`,
`Config/src/Config.cpp`, `CLI/src/VfsNavigator.cpp`), and from the RFCs, all of them marked Implemented:

- A require path must start with `./`, `../` or `@`. Anything else is an error: "require path must start with a
  valid prefix: ./, ../, or @".
- `./` and `../` are relative to the requiring module's parent. A module with children (a folder with
  `init.luau`) is its folder, so inside `pkg/init.luau`, `./x` is `pkg`'s sibling and `@self/x` is `pkg/x`.
- `@self` is the current module. Nothing overrides it.
- For any other `@alias`, Luau climbs from the requirer's parent, reading the configuration file (`.luaurc`, or
  `.config.luau`) at each level, until one defines that alias. So aliases are inherited one alias at a time. The climb
  stops where the host says the root is.
- On disk, `x` is `x.luau` or `x.lua`, or a folder `x` holding `init.luau` or `init.lua`. Two of these at once is an
  error, as is a folder with both `.luaurc` and `.config.luau`.
- A `.luaurc` also scopes `languageMode`, `lint`, `lintErrors`, `typeErrors` and `globals` to its folder.

The Roblox engine supports `./`, `../`, `@self` and `@game`, but not yet custom aliases. See STORIES.md for the
table and its sources.

## 3. The design

1. **The manifest is `neoc.json`**, the file neoc already reads for `main` and `allow`, extended with
   `dependencies`, `target`, `runtimes` and `mirrors`. A dependency is one string holding its full source,
   `"github:owner/repo#^1.2"`. Its key is the package's name. neoc edits the file in place and keeps the order of
   its keys.
2. **A package owns one name**, `[a-z0-9_]`. That name is the manifest key, the folder in `luau_packages/`, the alias
   (`@json`), the native entry point (`luaopen_json`) and the grant. There is no aliasing to another name, because
   `luaopen_` can't be renamed.
3. **One version of each package in a project**, chosen by a backtracking resolver that picks the newest version
   every requirer accepts and prefers what `neoc.lock` already has. When none fits, the error names each requirer and
   its range. A second package claiming a name the tree already has is refused. Global names (one `luaopen_json`,
   one `@json`) force this, and it is what pub, Bundler, uv and SwiftPM settled on.
4. **The lock is `neoc.lock`.** It records every package's version, source, tag, commit and checksums for every
   platform, its dependencies, and the grants. `run`, `bundle` and `compile` never write it and refuse a stale one.
   `--locked` refuses instead of writing.
5. **Packages are installed into `luau_packages/`**, git-ignored, as Pesde does. Each package is copied from the
   content-addressed store into `luau_packages/<name>/`. Two `.luaurc` files make Luau's own climb do the rest:
   - the project's `.luaurc` gets one alias per **direct** dependency, `"json": "./luau_packages/json"`;
   - `luau_packages/.luaurc` gets one alias per package in the tree, `"json": "./json"`.

   A package's file climbs to `luau_packages/` and finds every package. The project's own code climbs to the project
   root and finds only what the project declared, so there are no phantom dependencies. neoc owns only the aliases it
   wrote, and keeps every other key of the project's `.luaurc`. A user alias with a dependency's name is refused.
6. **A package keeps its own `.luaurc`**, scoped to its folder by Luau: `languageMode`, lints, globals, and aliases
   that point inside the package. Aliases that name its declared dependencies are removed from the installed copy, so
   the climb reaches `luau_packages/.luaurc` and the tree's single version. An alias that points outside the package
   and isn't a declared dependency is refused when the package is added.
7. **The climb stops at the project root.** A `.luaurc` above the project never changes what a require means.
8. **Targets.** A project names one target. A target is a profile: the host aliases its runtime provides, whether its
   runtime reads `.luaurc` aliases, and whether it loads native code. neoc ships five:

   | Target | Host aliases | Runtime reads aliases | Native code |
   |---|---|---|---|
   | `luau` | none | yes | no |
   | `lune` | `@lune` | yes | no |
   | `lute` | `@lute`, `@std` | yes | no |
   | `roblox` | `@game` | no | no |
   | `neoc` | `@std`, `@lib`, `@vnd` | yes | yes |

   A project can define more in `runtimes`. Each release lists the targets it supports. A release that supports
   `luau` works on every target. The resolver skips a release without the project's target and says why when that
   leaves nothing.
9. **Native modules are dependencies**, prebuilt per platform and neoc ABI, and locked with their checksums. Only the
   `neoc` target accepts them. A native package ships a typed `.luau` stub, `init.luau`, which editors and other
   tools read, beside its library. neoc's runtime loads the library through `luaopen_<name>` when the lock has a build
   for this machine.
10. **Consent at `add`, enforcement at run.** `neoc add` and `neoc update` ask once, listing every native module and
    every capability (`@std/net`, say) the new tree brings, with who needs it. The answer is recorded as a grant bound
    to the package's source. A new version that asks for more is held until it is accepted. Every target gets the
    prompt. Only neoc's runtime enforces it.
11. **`neoc check`** reads the project's `.luau` and `.lua` files and resolves every literal require under the
    target's rules. It reports each one that fails, with its file and line and the fix: an unprefixed path, a host
    alias the target lacks, a dependency that isn't declared.
12. **`neoc build`**, for a target whose runtime doesn't read aliases (`roblox`), writes a copy of the project and its
    packages with every `@<package>` require rewritten to a relative path. The output uses only `./`, `../`, `@self`
    and the target's host aliases.
13. **`neoc publish --dry-run <folder>`** checks a package before release. It refuses `x.lua` beside `x.luau`, an
    unprefixed require, an alias that leaves the package and isn't a declared dependency, native code with any target
    but `neoc`, and a host alias that a claimed target lacks.
14. **What is kept from the first POC**: full-URI sources (`github:`, `gitlab:`, `https:`, `file:`), Cargo range
    syntax, releases read from forge tags with `neoc-release.json`, builds chosen by platform and ABI, yanking,
    mirrors and checksums, live `file:` modules, `compile` and `bundle`, and the hardening against untrusted input.
15. **What is dropped**:
    - Lua's searchers (`package.path`, `package.cpath`, `LUA_PATH`, the all-in-one searcher and the hyphen rule),
      because Luau replaced them with require-by-string.
    - Coexisting major versions and `require --from`, because a project has one version per name.
    - Folder installs (`neoc module install --into`, `neoc init --from`), which existed for `package.cpath`.
    - `neoc.toml`, because `neoc.json` already exists.

## 4. What other toolchains taught

| Toolchain | Taken | Left |
|---|---|---|
| **Pesde** | Targets per package (`luau`, `lune`, `roblox`); a `luau_packages/` folder; aliases through `.luaurc` | `@pkg/<name>` under one alias, which splits the require name from the package name |
| **Wally** | One manifest and lock for Roblox projects | A `Packages/` tree of linker files that only Rojo understands |
| **Rojo** | Files to instances: a folder with `init.luau` becomes a ModuleScript with children | A separate sync tool and project file. `neoc build` writes what the target needs |
| **darklua** | Rewriting aliased requires to relative paths for Roblox; `excludes` for host modules | Reading only the nearest `.luaurc`, unlike Luau's per-alias climb; `path` mode silently preferring `.luau` over `.lua` |
| **luau-lsp** | Builds on Luau's Config and Require libraries, so it agrees with the runtimes | `.d.luau` only through an editor setting |
| **Lune** | Typed stubs behind a host alias (`@lune`) for the host's API | |
| **Cargo, uv, pub, SwiftPM** | Manifest plus lock; one version per name with explained conflicts (pub, uv, SwiftPM); prebuilt binaries tagged by platform (wheels) | `build.rs` and compiling at install |
| **Go** | Mirrors that change where bytes come from, never what they are; checksums | Minimal version selection, because old versions lack builds for the current ABI |
| **npm, pnpm** | A content-addressed store (pnpm) | Hoisting and phantom dependencies; install scripts |

## 5. Decisions, and the scenarios that hold them

| Decision | Where it is specified |
|---|---|
| Luau's require: prefixes, `@self`, `init.luau`, ambiguity, per-alias climb, the project root | `require.feature` |
| `luau_packages/`, the two `.luaurc` files, a package's own `.luaurc` | `luau-packages.feature` |
| One version per name, explained conflicts, a name claimed twice | `shared-dependencies.feature` |
| Targets, their profiles, releases filtered by target, custom runtimes | `targets.feature` |
| `neoc check`, `neoc build` for Roblox, `neoc publish --dry-run` | `check-build-publish.feature` |
| `neoc.json` read strictly and edited in place | `add-a-module.feature`, `update-and-remove.feature` |
| Consent once at `add`, held when a version asks for more | `permissions.feature` |
| Sources, ranges, releases, platforms, mirrors, local modules, shipping, untrusted input | the features of the same names |

## 6. Open questions

1. **Grant names for built-ins.** `@std/fs` in requires, but `std:fs` in neoc's grants today. One name for both is
   the obvious answer. Moving neoc to `@std/` reaches beyond the package manager.
2. **Roblox's custom aliases.** When the engine ships them, the `roblox` target's profile changes and `neoc build`
   stops rewriting. Nothing in a package changes.
3. **`.d.luau`.** Only an editor setting loads one today, and it describes globals. A neoc LSP could match
   `foo.d.luau` to `foo.lua`. Until then, a typed `init.luau` that returns `require("@self/impl")` is the advice.
4. **How a darklua-style single-file bundle finds native builds.** A `neoc bundle` carries its lock. A one-file
   bundle has nowhere to put it.
5. **Importing Wally and Pesde manifests** (STORIES.md, story 8). Not in this POC yet.
6. **Identity and the release protocol.** The POC still reads forge releases. A protocol of static files (Go's proxy,
   Swift's registry) is the leaning, and it is an owner's call.
7. **Lute's host aliases.** `@lute` and `@std` are assumed from its repository layout. Confirm them against Lute's
   documentation before relying on them.
