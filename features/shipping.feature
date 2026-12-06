Feature: Ship an app that carries its modules, so it runs without neoc.toml
  As a developer shipping an app
  I want compile and bundle to freeze the project's resolved tree into the app
  So that whoever runs it needs no neoc.toml, no resolution and, if I choose, no network

  Background:
    Given this machine is aarch64-apple-darwin running neoc 0.2.0
    And github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   | platforms                                      |
      | v0.1.5 | simd_json | native | aarch64-apple-darwin, x86_64-unknown-linux-gnu |
    And github:acme/http-client publishes
      | tag    | module      | kind | depends on                                           |
      | v2.0.1 | http_client | luau | simd_json=github:flying-dice/neoc-vnd-simd-json#^0.1 |
    And I ran "neoc add github:acme/http-client --yes"

  Scenario: Compiling freezes the tree and one platform's files into the app
    When I run "neoc compile --target x86_64-unknown-linux-gnu --out dist/app"
    Then it succeeds
    And the output says
      """
      Compiled for x86_64-unknown-linux-gnu into dist/app (2 module(s) inside)
      """

  Scenario: A compiled app runs with no network and no project around it
    Given I ran "neoc compile --target aarch64-apple-darwin --out dist/app"
    And the store is empty
    And github:flying-dice/neoc-vnd-simd-json cannot be reached
    When the app in "dist/app" requires "http_client"
    Then it loads http_client 2.0.1 from github:acme/http-client
    And nothing was read from the network

  Scenario: A compiled app keeps the permissions its project gave, for the sources they were given for
    Given I ran "neoc compile --target aarch64-apple-darwin --out dist/app"
    When the app in "dist/app" requires "simd_json"
    Then it loads simd_json 0.1.5 from github:flying-dice/neoc-vnd-simd-json

  Scenario: A compiled app on another platform is refused
    Given I ran "neoc compile --target x86_64-unknown-linux-gnu --out dist/app"
    When the app in "dist/app" requires "http_client"
    Then it fails saying "dist/app was compiled for x86_64-unknown-linux-gnu, and this machine is aarch64-apple-darwin"
    And the fix is "compile it with --target aarch64-apple-darwin"

  Scenario: Compiling for a platform a module was not built for names the module
    When I run "neoc compile --target x86_64-pc-windows-msvc --out dist/app"
    Then it fails saying "cannot compile for x86_64-pc-windows-msvc: simd_json 0.1.5 (github:flying-dice/neoc-vnd-simd-json) has builds for: aarch64-apple-darwin, x86_64-unknown-linux-gnu"

  Scenario: A bundle fetches the files for the machine it lands on, checked against its checksums
    Given I ran "neoc bundle --out dist/app"
    And the store is empty
    And this machine is x86_64-unknown-linux-gnu running neoc 0.2.0
    When the app in "dist/app" requires "simd_json"
    Then it loads simd_json 0.1.5 from github:flying-dice/neoc-vnd-simd-json
    And simd_json 0.1.5 was downloaded through github.com

  Scenario: A vendored bundle carries every platform's files and runs offline anywhere
    Given I ran "neoc bundle --out dist/app --vendor"
    And the store is empty
    And github:flying-dice/neoc-vnd-simd-json cannot be reached
    And this machine is x86_64-unknown-linux-gnu running neoc 0.2.0
    When the app in "dist/app" requires "simd_json"
    Then it loads simd_json 0.1.5 from github:flying-dice/neoc-vnd-simd-json
    And nothing was read from the network

  Scenario: A bundle says whether it carries the files
    When I run "neoc bundle --out dist/app"
    Then it succeeds
    And the output says
      """
      Bundled into dist/app; each machine fetches its own platform's files
      """

  Scenario: A local module is copied into the app as it is at that moment
    Given a native library "libmy_mod.dylib" built for neoc 0.2.0 is in "../my-mod/target/release"
    And I ran "neoc add file:../my-mod/target/release --yes"
    When I run "neoc compile --target aarch64-apple-darwin --out dist/app"
    Then it succeeds
    And the output mentions "note: my_mod is copied in from"
    And the output mentions "as it is now"

  Scenario: A compiled app's neoc.lock points a local module at its copy inside the app
    Given a Luau module tools with the files init.luau is in "../tools"
    And I ran "neoc add file:../tools"
    When I run "neoc compile --target aarch64-apple-darwin --out dist/app"
    Then it succeeds
    And "dist/app/neoc.lock" says tools's files are in the app's lib folder

  Scenario: A bundled app keeps its copy of a local module
    Given a Luau module tools with the files init.luau is in "../tools"
    And I ran "neoc add file:../tools"
    And I ran "neoc bundle --out dist/app"
    When the app in "dist/app" requires "tools"
    Then it loads tools dev from file://

  Scenario: A folder that is not an app is refused
    When the app in "dist/nothing" requires "simd_json"
    Then it fails saying "dist/nothing is not a compiled or bundled neoc app"

  Scenario: A bundle whose module has no build for this platform is refused
    Given github:acme/mac-only publishes
      | tag    | module   | kind   | platforms            |
      | v1.0.0 | mac_only | native | aarch64-apple-darwin |
    And I ran "neoc add github:acme/mac-only --yes"
    And I ran "neoc bundle --out dist/app"
    And this machine is x86_64-unknown-linux-gnu running neoc 0.2.0
    When the app in "dist/app" requires "mac_only"
    Then it fails saying "dist/app has no x86_64-unknown-linux-gnu build of mac_only 1.0.0"

  Scenario: Compiling again replaces the app
    Given I ran "neoc compile --target aarch64-apple-darwin --out dist/app"
    When I run "neoc compile --target x86_64-unknown-linux-gnu --out dist/app"
    Then it succeeds
    And "dist/app/neoc-app.toml" says target = "x86_64-unknown-linux-gnu"

  Scenario: Bundling again replaces the bundle
    Given I ran "neoc bundle --out dist/app --vendor"
    When I run "neoc bundle --out dist/app"
    Then it succeeds
    And the folder "dist/app" holds
      """
      neoc-app.toml
      neoc.lock
      """

  Scenario Outline: Shipping into a folder that is not an app is refused, and its files are kept
    Given the file "dist/notes.txt" exists
    When I run "<command>"
    Then it fails saying "dist is not empty and is not a neoc app"
    And the fix is "choose another --out, or empty it first"
    And the file "dist/notes.txt" is still there

    Examples:
      | command                                                |
      | neoc compile --target aarch64-apple-darwin --out dist  |
      | neoc bundle --out dist                                 |

  Scenario: Shipping into an app folder that also holds my files is refused
    Given I ran "neoc compile --target aarch64-apple-darwin --out dist/app"
    And the file "dist/app/notes.txt" exists
    When I run "neoc compile --target aarch64-apple-darwin --out dist/app"
    Then it fails saying "dist/app is not empty and is not a neoc app"
    And the file "dist/app/notes.txt" is still there

  Scenario: Shipping through a link is refused
    Given the file "elsewhere/notes.txt" exists
    And "dist" was replaced by a link to "elsewhere"
    When I run "neoc bundle --out dist"
    Then it fails saying "dist is a link; neoc does not ship an app through a link"
    And the file "elsewhere/notes.txt" is still there

  Scenario: Shipping over a file is refused
    Given the file "dist" exists
    When I run "neoc bundle --out dist"
    Then it fails saying "dist is not empty and is not a neoc app"
    And the file "dist" is still there

  Scenario Outline: A rebuild that fails keeps the app that was there
    Given I ran "neoc compile --target aarch64-apple-darwin --out dist/app"
    And the store is empty
    And github:flying-dice/neoc-vnd-simd-json cannot be reached
    When I run "<command>"
    Then it fails saying "cannot reach github.com to read github:flying-dice/neoc-vnd-simd-json"
    And "dist/app/neoc-app.toml" says target = "aarch64-apple-darwin"
    And the folder "dist" has nothing in it but app

    Examples:
      | command                                                         |
      | neoc compile --target x86_64-unknown-linux-gnu --out dist/app   |
      | neoc bundle --out dist/app --vendor                             |

  Scenario Outline: Two local modules with the same files both ship
    Given a Luau module tools with the files init.luau is in "../tools"
    And a Luau module helpers with the same files as the one in "../tools" is in "../helpers"
    And I ran "neoc add file:../tools"
    And I ran "neoc add file:../helpers"
    When I run "<command>"
    Then it succeeds

    Examples:
      | command                                                   |
      | neoc compile --target aarch64-apple-darwin --out dist/app |
      | neoc bundle --out dist/app                                |

  Scenario: Two local native modules whose libraries are the same bytes each ship their own library
    Given a native library "libaa.dylib" built for neoc 0.2.0 is in "../aa"
    And a native library "libbb.dylib" built for neoc 0.2.0 is in "../bb"
    And I ran "neoc add file:../aa --yes"
    And I ran "neoc add file:../bb --yes"
    And I ran "neoc compile --target aarch64-apple-darwin --out dist/app"
    When the app in "dist/app" requires "bb"
    Then it loads bb dev from file://
    And the file it loads says "fake library"

  Scenario: Two local modules whose files join into the same bytes each ship their own files
    Given the file "../alpha/neoc.toml" contains
      """
      [module]
      name = "alpha"
      """
    And the file "../alpha/init.luau" contains
      """
      -- a
      """
    And the file "../alpha/util.luau" contains
      """
      b
      """
    And the file "../beta/neoc.toml" contains
      """
      [module]
      name = "beta"
      """
    And the file "../beta/init.luau" contains
      """
      -- a
      b
      """
    And I ran "neoc add file:../alpha"
    And I ran "neoc add file:../beta"
    And I ran "neoc compile --target aarch64-apple-darwin --out dist/app"
    When the app in "dist/app" requires "beta"
    Then it loads the Luau file init.luau of beta dev
    And the file it loads says "b"

  Scenario Outline: A shipped app refuses a native build made for another neoc
    Given I ran "<ship>"
    And this machine is aarch64-apple-darwin running neoc 0.3.0
    When the app in "dist/app" requires "simd_json"
    Then it fails saying "dist/app's simd_json 0.1.5 was built for another neoc (its module ABI differs from this neoc's)"
    And the fix is "compile or bundle it again with neoc 0.3.0"

    Examples:
      | ship                                                       |
      | neoc compile --target aarch64-apple-darwin --out dist/app  |
      | neoc bundle --out dist/app --vendor                        |

  Scenario: A shipped app runs on a newer neoc whose native modules are unchanged
    Given I ran "neoc compile --target aarch64-apple-darwin --out dist/app"
    And neoc 0.2.1 builds native modules the same way as neoc 0.2.0
    And this machine is aarch64-apple-darwin running neoc 0.2.1
    When the app in "dist/app" requires "simd_json"
    Then it loads simd_json 0.1.5 from github:flying-dice/neoc-vnd-simd-json

  Scenario Outline: A file added to a local module since it was locked is shipped with it
    Given a Luau module tools with the files init.luau is in "../tools"
    And I ran "neoc add file:../tools"
    And the file "../tools/format.luau" exists
    And I ran "<ship>"
    When the app in "dist/app" requires "tools.format"
    Then it loads the Luau file format.luau of tools dev

    Examples:
      | ship                                                       |
      | neoc compile --target aarch64-apple-darwin --out dist/app  |
      | neoc bundle --out dist/app                                 |

  Scenario: A shipped app can be read by everyone, like any folder neoc writes
    When I run "neoc compile --target aarch64-apple-darwin --out dist/app"
    Then it succeeds
    And "dist/app" can be read by everyone

  Scenario: Shipping a local module whose folder has gone says so
    Given a Luau module tools with the files init.luau is in "../tools"
    And I ran "neoc add file:../tools"
    And the folder "../tools" was moved to "../tools-old"
    When I run "neoc compile --target aarch64-apple-darwin --out dist/app"
    Then it fails saying "tools's folder"
    And the output does not mention "Compiled"

