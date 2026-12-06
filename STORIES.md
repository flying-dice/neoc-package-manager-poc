# Stories: working alongside the big Luau runtimes

neoc's package manager is a toolchain first. People should be able to use it for the Luau runtimes they already
have, and move to neoc's runtime later. Runtimes are walls: what Luau and the runtimes built on it have converged on
is accommodated as it is. Community toolchains (luau-lsp, StyLua, selene, darklua, Rojo, Wally, Pesde) are lessons
to learn from, and neoc replaces them.

## What the runtimes have converged on

These are the walls. Each one is cited, so it can be checked again when a runtime changes.

| Convention | Luau (language, `luau` CLI, Lute) | Roblox engine | Lune and similar | Source |
|---|---|---|---|---|
| A require starts with `./`, `../` or `@`; an unprefixed require is an error | Yes | Yes | Yes | Luau RFC "Amended Require Syntax and Resolution Semantics"; `Require/src/RequireNavigator.cpp` |
| `@self` means the current module's children; `./` in a module with children means its siblings | Yes | Yes, since 20 May 2025 | Yes | Luau RFC "Abstract module paths and init.luau"; Roblox "Introducing Require-by-String" |
| A module with children is a folder with `init.luau` (or a ModuleScript with children in Roblox) | Yes | Yes (an implicit `Init` child was removed in 2025) | Yes | as above |
| `x.lua` and `x.luau` (or `x/init.luau`) together is an error | Yes | not applicable (instances) | Yes | `CLI/src/VfsNavigator.cpp` |
| `.luaurc` aliases, found by climbing from the requirer one alias at a time; the host decides where the root is | Yes | **No**: custom aliases are "in development" | Yes | `Require.h`; `RequireNavigator.cpp`; Roblox announcement |
| `.luaurc` also scopes `languageMode`, lints and globals to its folder | Yes | not applicable | Yes | `Config/src/Config.cpp` |
| A host's own modules sit under an alias of the host's choosing | Lute `@std`, `@lute` | `@game` (since 8 January 2026) | `@lune` | Roblox announcement; runtime docs |
| Native code in a package | No | No | No | none of them load native modules from packages |

Unknown, and to check before relying on it: Roblox changes after January 2026; whether Lute's runtime reads
`.luaurc` aliases for packages (its repository says its `batteries` libraries become packages "once a good dependency
management solution is in place").

## Who

- **Roblox developer**: writes Luau for an experience, syncs files into Studio, ships through Roblox.
- **Standalone Luau scripter**: uses Lune, Lute, Zune or the `luau` CLI for tools, automation and servers.
- **Game studio engineer**: embeds Luau in their own engine (Luau's README names Alan Wake 2, Warframe, Farming
  Simulator 25 and Second Life), with a host API only their engine provides.
- **Package author**: publishes one Luau library for as many of these runtimes as it can serve.
- **neoc adopter**: has a project on one of these runtimes and moves it to neoc's runtime.

## Stories

### 1. Use neoc's toolchain on my runtime without installing neoc's runtime

As a standalone Luau scripter, I want to add, lock and install packages with neoc and run them with Lune, Lute or
`luau`, so that I get a lock, consent and one version per name without changing runtime.

- `neoc add` and `neoc install` produce only plain files: `luau_packages/<name>/` and the `aliases` in `.luaurc`.
  Nothing in a project needs neoc's runtime to resolve.
- Every require that neoc's install makes resolvable resolves the same way under Luau's own navigator.
- `neoc check` reports a require that the project's target can't resolve, with the file and line, and the
  command or spelling that fixes it.

### 2. Ship the same packages to Roblox

As a Roblox developer, I want to use packages from neoc in an experience, so that I don't need a separate Roblox-only
package manager.

- A project can name `roblox` as its target. The resolver accepts only releases that list `roblox`.
- `neoc build --target roblox` writes a tree whose requires use only `./`, `../`, `@self` and `@game`. Every
  `@<package>` alias is rewritten to a relative path to where the package is placed, because the engine has no custom
  aliases yet.
- A package with native code, or one that requires a neoc built-in, is refused for the `roblox` target, by name.
- When Roblox ships custom aliases, the rewrite becomes unnecessary. Turning it off is a change to the target, not to
  any package.

### 3. Publish once, for every runtime that can run it

As a package author, I want to declare which runtimes my package supports and have neoc check that claim, so that
people on each runtime can trust it.

- A release lists its targets. Pure Luau that uses only `./`, `../`, `@self` and its declared dependencies is target
  `luau`, which every runtime accepts.
- `neoc publish` refuses a release whose files break a convention every runtime shares: `x.lua` beside `x.luau`, an
  unprefixed require, a `.luaurc` alias that points outside the package and isn't a declared dependency.
- `neoc publish` refuses a target claim the files contradict: a host alias such as `@lune/fs` in a release that
  claims `roblox`, or native code in a release that claims anything but `neoc`.

### 4. Bring my own engine

As a game studio engineer, I want to describe my engine's host API and rules once, so that packages work in my engine
and neoc never has to know about it.

- A target is a named profile: which host aliases it provides (`@game`, `@lune`, `@std` and so on), whether its
  runtime reads `.luaurc` aliases, and whether it loads native code. `luau`, `roblox`, `lune` and `neoc` ship with
  neoc, and a project can define its own.
- Typed stubs for a target's host API sit behind the same aliases (Lune's typedef pattern), so editors see the API
  without the engine.

### 5. Keep each package's settings to itself

As anyone installing packages, I want a dependency's `.luaurc` to affect only its own files, so that a nonstrict
library doesn't change my strict project, and its aliases don't capture mine.

- An installed package keeps its own `.luaurc` (`languageMode`, lints, globals, and aliases that point inside the
  package). Luau scopes these to the package's folder.
- Aliases in that `.luaurc` that name the package's declared dependencies are removed from the installed copy, so
  the project's alias (one version per name) applies through Luau's climb.
- The climb stops at the project root. A `.luaurc` above the project never changes what a require means.

### 6. Have my editor understand every target

As any of these users, I want go-to-definition and types to work for packages and for my runtime's host API, so
that the toolchain feels whole.

- Every alias neoc writes points at real files inside the project.
- A native package ships a typed `.luau` stub, which the editor reads while neoc's runtime loads the native build.

### 7. Move my project to neoc's runtime

As a neoc adopter, I want to change my project's target to `neoc` and be told exactly what to change, so that moving
costs only what really differs.

- Changing the target re-runs resolution for the new target, and keeps every package that supports it at its
  locked version.
- Each require of a host alias the new target lacks (such as `@lune/fs`) is reported with its file and line, and the
  neoc equivalent when there is one.
- The grants recorded at `add` carry over, and neoc's runtime starts enforcing them.

### 8. Bring my existing package list

As a Roblox developer or Lune scripter with a Wally or Pesde project, I want neoc to read my existing manifest, so
that switching toolchains doesn't start with retyping it.

- `neoc init --from wally.toml` or `--from pesde.toml` writes `neoc.json` with the same dependencies and target.
- Dependencies neoc can't map are listed by name, with the reason.

## Not in these stories

- Running packages inside Roblox Studio, or in another engine, is that runtime's job. neoc builds and checks what
  goes in.
- Native code for runtimes other than neoc.
