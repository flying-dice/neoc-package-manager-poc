Feature: Work on a module locally and use it live
  As a module author
  I want to point a project at my module's build folder
  So that I rebuild with cargo and the next run uses the new build, with no copy or reinstall

  Background:
    Given this machine is aarch64-apple-darwin running neoc 0.2.0

  Scenario: A cargo build folder is a local module
    Given a native library "libmy_mod.dylib" built for neoc 0.2.0 is in "../my-mod/target/release"
    When I run "neoc add file:../my-mod/target/release --yes"
    Then it succeeds
    And neoc.toml is
      """
      allow = ["my_mod"]

      [dependencies]
      my_mod = "file:../my-mod/target/release"
      """
    And neoc.lock has my_mod dev from the folder "../my-mod/target/release"

  Scenario: A local module is used where it is, so a rebuild is picked up by the next run
    Given a native library "libmy_mod.dylib" built for neoc 0.2.0 is in "../my-mod/target/release"
    And I ran "neoc add file:../my-mod/target/release --yes"
    And a native library "libmy_mod.dylib" built for neoc 0.2.0 is in "../my-mod/target/release"
    When the project's code requires "my_mod"
    Then it loads "../my-mod/target/release/libmy_mod.dylib"
    And its entry point is luaopen_my_mod
    And nothing was downloaded

  Scenario: An absolute file:// address works too
    Given a native library "neoc-my_mod.dylib" built for neoc 0.2.0 is in "../my-mod/out"
    And I ran "neoc add file:../my-mod/out --yes"
    When I run "neoc list"
    Then it succeeds
    And the output mentions "my_mod dev  file://"

  Scenario: An unpacked release archive is a local module with its version
    Given a native library "neoc-simd_json.dylib" built for neoc 0.2.0 is in "../vendor/simd_json"
    And the file "../vendor/simd_json/manifest.json" contains
      """
      {"name": "simd_json", "version": "0.1.3", "target": "aarch64-apple-darwin", "library": "neoc-simd_json.dylib"}
      """
    When I run "neoc add file:../vendor/simd_json --yes"
    Then it succeeds
    And neoc.lock has simd_json 0.1.3 from the folder "../vendor/simd_json"

  Scenario: A local library built for another neoc is refused when it is added
    Given a native library "libmy_mod.dylib" built for neoc 0.1.0 is in "../my-mod/target/release"
    When I run "neoc add file:../my-mod/target/release --yes"
    Then it fails saying "my_mod from file://"
    And it fails saying "cannot be used here: it was built for another neoc"

  Scenario: A library that is not a neoc module is refused
    Given a library "libsomething.dylib" that is not a neoc module is in "../native"
    When I run "neoc add file:../native --yes"
    Then it fails saying "cannot be used here: it is not a neoc module (its library carries no module ABI)"

  Scenario: Two libraries for one module in a folder are refused rather than guessed between
    Given a native library "libmy_mod.dylib" built for neoc 0.2.0 is in "../my-mod/out"
    And a native library "neoc-my_mod.dylib" built for neoc 0.2.0 is in "../my-mod/out"
    When I run "neoc add file:../my-mod/out --yes"
    Then it fails saying "has more than one library for my_mod (libmy_mod.dylib, neoc-my_mod.dylib)"
    And the fix is "keep one of them, such as neoc-my_mod.dylib"

  Scenario: A local Luau module names itself in its neoc.toml
    Given a Luau module tools with the files init.luau, fs.luau is in "../tools"
    When I run "neoc add file:../tools"
    Then it succeeds
    And neoc.lock has tools dev from the folder "../tools"

  Scenario: A local module's own file: dependencies are relative to it
    Given a Luau module tools with the files init.luau is in "../tools"
    And a Luau module helpers with the files init.luau is in "../helpers"
    And the module in "../tools" depends on helpers = "file:../helpers"
    When I run "neoc add file:../tools"
    Then it succeeds
    And neoc.lock has helpers dev from the folder "../helpers"

  Scenario: A dependency added to a local module is picked up on the next run
    Given a Luau module tools with the files init.luau is in "../tools"
    And a Luau module helpers with the files init.luau is in "../helpers"
    And I ran "neoc add file:../tools"
    And the module in "../tools" depends on helpers = "file:../helpers"
    When the code of tools requires "helpers"
    Then it loads the Luau file init.luau of helpers dev

  Scenario: A local module whose dependencies changed makes neoc.lock out of date
    Given a Luau module tools with the files init.luau is in "../tools"
    And a Luau module helpers with the files init.luau is in "../helpers"
    And I ran "neoc add file:../tools"
    And the module in "../tools" depends on helpers = "file:../helpers"
    When I run "neoc install --locked"
    Then it fails saying "neoc.lock is out of date: tools now needs helpers"

  Scenario: A dependency a local module drops makes neoc.lock out of date
    Given a Luau module tools with the files init.luau is in "../tools"
    And a Luau module helpers with the files init.luau is in "../helpers"
    And the module in "../tools" depends on helpers = "file:../helpers"
    And I ran "neoc add file:../tools"
    And the file "../tools/neoc.toml" contains
      """
      [module]
      name = "tools"
      """
    When I run "neoc install --locked"
    Then it fails saying "neoc.lock is out of date: tools no longer needs helpers"

  Scenario: A local module's dependency on a range neoc.lock still meets keeps the lock
    Given github:acme/fast-hash publishes
      | tag    | module    | kind |
      | v1.2.0 | fast_hash | luau |
    And a Luau module tools with the files init.luau is in "../tools"
    And the module in "../tools" depends on fast_hash = "github:acme/fast-hash#^1.2"
    And I ran "neoc add file:../tools"
    And the module in "../tools" depends on fast_hash = "github:acme/fast-hash#>=1.0, <2"
    When I run "neoc install --locked"
    Then it succeeds

  Scenario: A local module's dependency on a range neoc.lock no longer meets makes it out of date
    Given github:acme/fast-hash publishes
      | tag    | module    | kind |
      | v1.2.0 | fast_hash | luau |
      | v2.0.0 | fast_hash | luau |
    And a Luau module tools with the files init.luau is in "../tools"
    And the module in "../tools" depends on fast_hash = "github:acme/fast-hash#^1.2"
    And I ran "neoc add file:../tools"
    And the module in "../tools" depends on fast_hash = "github:acme/fast-hash#^2"
    When I run "neoc install --locked"
    Then it fails saying "neoc.lock is out of date: tools now needs fast_hash = 'github:acme/fast-hash#^2'"

  Scenario: An unpacked release archive whose manifest gains a dependency makes neoc.lock out of date
    Given a native library "neoc-simd_json.dylib" built for neoc 0.2.0 is in "../vendor/simd_json"
    And the file "../vendor/simd_json/manifest.json" contains
      """
      {"name": "simd_json", "version": "0.1.3", "target": "aarch64-apple-darwin", "library": "neoc-simd_json.dylib"}
      """
    And a Luau module helpers with the files init.luau is in "../helpers"
    And I ran "neoc add file:../vendor/simd_json --yes"
    And the file "../vendor/simd_json/manifest.json" contains
      """
      {"name": "simd_json", "version": "0.1.3", "target": "aarch64-apple-darwin", "library": "neoc-simd_json.dylib",
       "dependencies": {"helpers": "file:../../helpers"}}
      """
    When I run "neoc install --locked"
    Then it fails saying "neoc.lock is out of date: simd_json now needs helpers"

  Scenario: A local module whose folder has gone is named, not looked for in the lock
    Given a Luau module tools with the files init.luau is in "../tools"
    And I ran "neoc add file:../tools"
    And the folder "../tools" was moved to "../tools-old"
    When I run "neoc install --locked"
    Then it fails saying "neoc.lock is out of date: tools's folder"
    And it fails saying "has gone"
    When I run "neoc install"
    Then it fails saying "tools's folder"
    And it fails saying "does not exist or is not a folder (needed by your project)"
    And the fix is "put it back, or change tools in the neoc.toml that names it"

  Scenario: A local library that was renamed is found again
    Given a native library "libmy_mod.dylib" built for neoc 0.2.0 is in "../my-mod/target/release"
    And I ran "neoc add file:../my-mod/target/release --yes"
    And the file "../my-mod/target/release/libmy_mod.dylib" was deleted
    And a native library "neoc-my_mod.dylib" built for neoc 0.2.0 is in "../my-mod/target/release"
    When the project's code requires "my_mod"
    Then it loads "../my-mod/target/release/neoc-my_mod.dylib"

  Scenario: A local library that was deleted is reported, not loaded
    Given a native library "libmy_mod.dylib" built for neoc 0.2.0 is in "../my-mod/target/release"
    And I ran "neoc add file:../my-mod/target/release --yes"
    And the file "../my-mod/target/release/libmy_mod.dylib" was deleted
    When the project's code requires "my_mod"
    Then it fails saying "my_mod's library ("
    And it fails saying "libmy_mod.dylib) has gone"
    And the fix is "rebuild it, or put a library for my_mod in"
    When I run "neoc install --locked"
    Then it fails saying "my_mod's library ("

  Scenario: An unpacked release archive whose library was deleted is reported, not loaded
    Given a native library "neoc-simd_json.dylib" built for neoc 0.2.0 is in "../vendor/simd_json"
    And the file "../vendor/simd_json/manifest.json" contains
      """
      {"name": "simd_json", "version": "0.1.3", "target": "aarch64-apple-darwin", "library": "neoc-simd_json.dylib"}
      """
    And I ran "neoc add file:../vendor/simd_json --yes"
    And the file "../vendor/simd_json/neoc-simd_json.dylib" was deleted
    When the project's code requires "simd_json"
    Then it fails saying "simd_json's library ("
    And it fails saying "neoc-simd_json.dylib) has gone"

  Scenario: A local module nothing needs any more may be broken
    Given a Luau module zeta with the files init.luau is in "../zeta"
    And a Luau module alpha with the files init.luau is in "../alpha"
    And the module in "../zeta" depends on alpha = "file:../alpha"
    And I ran "neoc add file:../zeta"
    And the file "../zeta/neoc.toml" contains
      """
      [module]
      name = "zeta"
      """
    And the file "../alpha/init.luau" was deleted
    When I run "neoc install"
    Then it succeeds
    And neoc.lock does not have alpha

  Scenario: My code can require a local Luau module's files
    Given a Luau module tools with the files init.luau, fs.luau is in "../tools"
    And I ran "neoc add file:../tools"
    When the project's code requires "tools.fs"
    Then it loads "../tools/fs.luau"

  Scenario: A local Luau module with no name is refused
    Given the file "../nameless/init.luau" exists
    When I run "neoc add file:../nameless"
    Then it fails saying "is a Luau module without a name"
    And the fix is "to its neoc.toml"

  Scenario: A path that is not there
    When I run "neoc add file:../nowhere"
    Then it fails saying "does not exist or is not a folder"

  Scenario: A project in a folder whose name holds "#" keeps working
    Given a Luau module tools with the files init.luau is in "mods/tools"
    And I ran "neoc add file:mods/tools"
    And the folder "." was moved to "../C#/project"
    When I run "neoc list"
    Then it succeeds
    And the output mentions "tools"

  Scenario Outline: A path with an "@" in it is shown as it is
    When I run "neoc add file:../<path>"
    Then it fails saying "<path> does not exist or is not a folder"

    Examples:
      | path        |
      | @acme/tools |
      | a@b/tools   |

  Scenario: A published module cannot depend on a path on its author's machine
    Given github:acme/http-client publishes
      | tag    | module      | kind | depends on                 |
      | v2.0.1 | http_client | luau | helpers=file:../helpers    |
    When I run "neoc add github:acme/http-client"
    Then it fails saying "http_client 2.0.1 (github:acme/http-client) depends on helpers = 'file:../helpers', a path on its author's machine"
    And the fix is "ask the author of github:acme/http-client to publish helpers and depend on its release"

  Scenario: An absolute path is used as it is
    When I run "neoc add file:///nowhere/at/all"
    Then it fails saying "/nowhere/at/all does not exist or is not a folder"

  Scenario: A local module whose neoc.toml is broken says so
    Given the file "../tools/init.luau" exists
    And the file "../tools/neoc.toml" contains
      """
      [module
      """
    When I run "neoc add file:../tools"
    Then it fails saying "neoc.toml is not valid TOML"

  Scenario: neoc.lock records a local module's folder relative to the project
    Given a Luau module tools with the files init.luau is in "tools"
    When I run "neoc add file:tools"
    Then it succeeds
    And "neoc.lock" says it has tools from "file:tools"

  Scenario Outline: A project moved with its local modules still finds them
    Given a Luau module tools with the files init.luau is in "app/tools"
    And a native library "libmy_mod.dylib" built for neoc 0.2.0 is in "app/my-mod"
    And I am in the folder "app"
    And I ran "neoc add file:tools"
    And I ran "neoc add file:my-mod --yes"
    And the folder "app" was moved to "moved"
    When I run "neoc require <name> <flags>"
    Then it loads "<file>"

    Examples:
      | name   | flags    | file                        |
      | tools  |          | moved/tools/init.luau       |
      | tools  | --locked | moved/tools/init.luau       |
      | my_mod | --locked | moved/my-mod/libmy_mod.dylib |

  Scenario: A local module written as an absolute path that no longer matches neoc.lock makes it out of date
    Given a Luau module tools with the files init.luau is in "shared/tools"
    And I am in the folder "app"
    And neoc.toml points tools at the absolute path of "shared/tools"
    And I ran "neoc install"
    And the folder "app" was moved to "deeper/app"
    When I run "neoc install --locked"
    Then it fails saying "neoc.lock is out of date: neoc.toml's tools is file://"
    And the fix is "run neoc install without --locked, and commit the new neoc.lock"

  Scenario: A local module with files in a hidden folder installs again from its lock
    Given a Luau module tools with the files init.luau, .cache/x.luau is in "../tools"
    And I ran "neoc add file:../tools"
    When I run "neoc install --locked"
    Then it succeeds

  Scenario: A local module's files in a folder named like the store's mark are left out, not locked
    Given a Luau module tools with the files init.luau, .complete/x.luau is in "../tools"
    And I ran "neoc add file:../tools"
    When I run "neoc install --locked"
    Then it succeeds
    And neoc.lock lists the files init.luau for tools

