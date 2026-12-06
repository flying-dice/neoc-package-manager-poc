Feature: Files a source or a hand-edited file names never reach outside where neoc keeps them
  As a developer installing modules other people publish
  I want neoc to refuse a release, a neoc.lock or a folder note that names a file outside its own place
  So that a careless or hostile index can never write over or delete my files

  Background:
    Given this machine is aarch64-apple-darwin running neoc 0.2.0

  Scenario Outline: A release whose index lists a file outside the module is skipped, with a note
    Given github:acme/tools publishes
      | tag    | module | kind | files                |
      | v1.0.0 | tools  | luau | init.luau            |
      | v1.1.0 | tools  | luau | init.luau, <file>    |
    When I run "neoc add github:acme/tools"
    Then it succeeds
    And the output mentions "note: skipped release v1.1.0: its neoc-release.json lists the file '<file>' for tools, which is not a path inside the module"
    And neoc.lock has tools 1.0.0 from github:acme/tools

    Examples:
      | file                  |
      | ../../escape.luau     |
      | /tmp/escape.luau      |
      | lib/../../escape.luau |
      | C:/escape.luau        |
      | .complete/x.luau      |
      | .Complete/x.luau      |

  Scenario: A release whose index names a module with a name Lua cannot require is skipped, with a note
    Given github:acme/tools publishes
      | tag    | module   | kind |
      | v1.0.0 | tools    | luau |
      | v1.1.0 | tools    | luau |
      | v1.1.0 | ../evil  | luau |
    When I run "neoc add github:acme/tools --module tools"
    Then it succeeds
    And the output mentions "note: skipped release v1.1.0: its neoc-release.json names a module '../evil', which is not a module name"
    And neoc.lock has tools 1.0.0 from github:acme/tools

  Scenario Outline: A neoc.lock edited to name a place outside the store is refused before anything is written
    Given github:acme/tools publishes
      | tag    | module | kind |
      | v1.0.0 | tools  | luau |
    And I ran "neoc add github:acme/tools"
    And the store is empty
    And someone edited "neoc.lock", replacing "<old>" with "<new>"
    When I run "neoc install --locked"
    Then it fails saying "neoc.lock is damaged: package 'tools 1.0.0 github:acme/tools' <problem>"
    And the fix is "delete it and run neoc install"
    And there is no file "../escape.luau"

    Examples:
      | old              | new                 | problem                                                      |
      | "init.luau"      | "../../../escape.luau" | lists the file '../../../escape.luau', which is not a path inside the module |
      | sha256 = "       | sha256 = "../../    | has a build whose sha256 is not a sha256 checksum            |
      | name = "tools"   | name = "../tools"   | is named '../tools', which is not a module name              |
      | "init.luau"      | ".complete"         | lists the file '.complete', which is not a path inside the module |
      | "init.luau"      | ".COMPLETE"         | lists the file '.COMPLETE', which is not a path inside the module |

  Scenario Outline: A folder note edited to reach outside the folder is refused, and nothing is deleted
    Given github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   |
      | v0.1.5 | simd_json | native |
    And github:acme/http-client publishes
      | tag    | module      | kind | depends on                                           |
      | v2.0.1 | http_client | luau | simd_json=github:flying-dice/neoc-vnd-simd-json#^0.1 |
      | v2.1.0 | http_client | luau |                                                      |
    And I ran "neoc module install github:acme/http-client#=2.0.1 --into mods"
    And the file "precious.txt" exists
    And someone edited "mods/neoc-simd_json.toml", replacing "<old>" with "<new>"
    When I run "neoc module install github:acme/http-client#^2.1 --into mods"
    Then it fails saying "mods/neoc-simd_json.toml is damaged: <problem>"
    And the file "precious.txt" is still there

    Examples:
      | old                  | new              | problem                                                    |
      | neoc-simd_json.dylib | ../precious.txt  | it lists '../precious.txt', which is not a file in the folder |
      | name = "simd_json"   | name = "../simd" | it names the module '../simd', which is not a module name  |
      | name = "simd_json"   | name = 3         | it names the module 3, which is not a module name          |
      | name = "simd_json"   | name = [         | it is not valid TOML                                       |
      | version = "0.1.5"    | version = "new"  | its version 'new' is not a version                         |
      | version = "0.1.5"    | version = 1      | its version 1 is not a version                             |
      | kind = "native"      | kind = "wasm"    | its kind 'wasm' is neither luau nor native                 |
      | source =             | origin =         | its source, spec or sha256 is missing                      |
      | requested = false    | requested = "no" | it does not say whether the module was asked for           |
      | dependencies = {}    | dependencies = 3 | its dependencies are not a table                           |
      | files = ["neoc-simd_json.dylib"] | files = [] | it lists no files                                |
      | files = ["neoc-simd_json.dylib"] | files = "neoc-simd_json.dylib" | it lists no files            |

  Scenario: Removing a module from a folder removes a link in its place, never what the link points to
    Given github:acme/tools publishes
      | tag    | module | kind |
      | v1.0.0 | tools  | luau |
      | v2.0.0 | tools  | luau |
    And I ran "neoc module install github:acme/tools#=1.0.0 --into mods"
    And the file "mine/notes.txt" exists
    And "mods/tools" was replaced by a link to "../mine"
    When I run "neoc module install github:acme/tools#^2 --into mods"
    Then it succeeds
    And the file "mine/notes.txt" is still there
    And the folder "mods" holds
      """
      neoc-tools.toml
      tools/init.luau
      """

  Scenario Outline: A local module that names itself with a path is refused
    Given the file "../tools/init.luau" exists
    And the file "../tools/neoc.toml" contains
      """
      [module]
      name = "../evil"
      """
    When I run "<command>"
    Then it fails saying "names its module '../evil', which is not a module name"
    And there is no file "evil"

    Examples:
      | command                                     |
      | neoc add file:../tools                      |
      | neoc module install file:../tools --into mods |


  Scenario Outline: A local module's damaged manifest.json is refused, not crashed on
    Given a native library "neoc-tools.dylib" built for neoc 0.2.0 is in "../tools"
    And the file "../tools/manifest.json" contains
      """
      <manifest>
      """
    When I run "neoc add file:../tools --yes"
    Then it fails saying "<error>"
    And there is no neoc.toml

    Examples:
      | manifest                                                                     | error                                                    |
      | not json                                                                     | manifest.json is not valid JSON                          |
      | ["tools"]                                                                    | manifest.json is damaged: it is not a JSON object        |
      | {"library": "neoc-tools.dylib"}                                              | manifest.json is damaged: it has no name                 |
      | {"name": "tools", "library": "../neoc-tools.dylib"}                          | its library '../neoc-tools.dylib' is not a file in its folder |
      | {"name": "tools", "library": "neoc-tools.dylib", "version": 3}               | manifest.json is damaged: its version is not text        |
      | {"name": "tools", "library": "neoc-tools.dylib", "target": ["x"]}            | manifest.json is damaged: its target is not text         |
      | {"name": "tools", "library": "neoc-tools.dylib", "dependencies": {"a": 1}}   | its dependencies are not a table of names to sources     |
      | {"name": "tools", "library": "gone.dylib"}                                   | names the library gone.dylib, which is not in its folder |

  Scenario Outline: A local module's damaged neoc.toml is refused, not crashed on
    Given the file "../tools/init.luau" exists
    And the file "../tools/neoc.toml" contains
      """
      <toml>
      """
    When I run "neoc add file:../tools"
    Then it fails saying "<error>"
    And there is no neoc.toml

    Examples:
      | toml                                                  | error                                                       |
      | module = 3                                            | neoc.toml is damaged: [module] is not a table               |
      | module = { name = 3 }                                 | neoc.toml is damaged: its module name is not text           |
      | dependencies = 3                                      | neoc.toml is damaged: [dependencies] is not a table of names to sources |
      | dependencies = { helpers = 3 }                        | neoc.toml is damaged: [dependencies] is not a table of names to sources |

  Scenario Outline: A local module holding a link is refused, never followed out of its folder
    Given a Luau module tools with the files init.luau is in "../tools"
    And a Luau module shared with the files util.luau is in "../shared"
    And "../tools/<entry>" was replaced by a link to "<target>"
    When I run "neoc add file:../tools"
    Then it fails saying "<entry> is a link; neoc copies a local module's own files, never what a link points to"
    And there is no neoc.toml

    Examples:
      | entry      | target              |
      | leak.luau  | ../shared/util.luau |
      | lib        | ../shared           |
      | gone.luau  | ../nowhere.luau     |

  Scenario: A local module's file whose name cannot be stored everywhere is refused, not left out
    Given a Luau module tools with the files init.luau, a:b.luau is in "../tools"
    When I run "neoc add file:../tools"
    Then it fails saying "a:b.luau has a name neoc cannot store on every system"
    And the fix is "rename it without ':' or '\'"

  Scenario Outline: A file neoc reads that is not UTF-8 text is refused, not crashed on
    Given github:acme/tools publishes
      | tag    | module | kind |
      | v1.0.0 | tools  | luau |
    And the file "../tools/init.luau" exists
    And the file "<file>" holds bytes that are not UTF-8 text
    When I run "<command>"
    Then it fails saying "<error>"

    Examples:
      | file                | command                     | error                                         |
      | neoc.toml           | neoc install                | neoc.toml is not valid TOML: it is not UTF-8 text |
      | ../tools/neoc.toml  | neoc add file:../tools      | neoc.toml is not valid TOML: it is not UTF-8 text |
      | ../home/config.toml | neoc add github:acme/tools  | config.toml is not valid TOML: it is not UTF-8 text |
      | mods/neoc-tools.toml | neoc module list mods      | mods/neoc-tools.toml is damaged: it is not UTF-8 text |

  Scenario: A neoc.lock that is not UTF-8 text is damaged
    Given github:acme/tools publishes
      | tag    | module | kind |
      | v1.0.0 | tools  | luau |
    And I ran "neoc add github:acme/tools"
    And the file "neoc.lock" holds bytes that are not UTF-8 text
    When I run "neoc install"
    Then it fails saying "neoc.lock is damaged: it is not UTF-8 text"

  Scenario: A folder named like a folder note is refused, not crashed on
    Given the file "mods/neoc-tools.toml/inside" exists
    When I run "neoc module list mods"
    Then it fails saying "mods/neoc-tools.toml is damaged: it is not a file neoc can read"

  Scenario Outline: A local Luau module that no longer loads is named, not crashed on
    Given a Luau module tools with the files init.luau is in "../tools"
    And I ran "neoc add file:../tools"
    And <change>
    When I run "<command>"
    Then it fails saying "no longer holds the Luau module tools"

    Examples:
      | change                                                   | command                                            |
      | the file "../tools/init.luau" was deleted                | neoc install --locked                              |
      | the file "../tools/init.luau" was deleted                | neoc compile --target aarch64-apple-darwin --out dist/app |
      | someone edited "../tools/neoc.toml", replacing "tools" with "other" | neoc bundle --out dist/app             |

  Scenario Outline: A shipped app whose own files are damaged is refused, not crashed on
    Given the file "app/neoc-app.toml" contains
      """
      <info>
      """
    When the app in "app" requires "tools"
    Then it fails saying "<error>"

    Examples:
      | info                         | error                                                                  |
      | kind = "other"               | app/neoc-app.toml is damaged: it does not say whether the app is compiled or a bundle |
      | kind = "compiled"            | app/neoc-app.toml is damaged: it does not say which platform it was compiled for |
      | allow = 3                    | app/neoc-app.toml is damaged: its allow is not a list of module names  |
      | kind = [                     | app/neoc-app.toml is damaged: it does not say whether the app is compiled or a bundle |
      | kind = "bundle"              | app has no neoc.lock, so it is not a whole neoc app                    |

  Scenario Outline: A file neoc reads that is nested too deeply is refused, not crashed on
    Given the file "../tools/init.luau" exists
    And the file "<file>" is nested 100000 levels deep
    When I run "<command>"
    Then it fails saying "<error>"

    Examples:
      | file                  | command                  | error                                               |
      | neoc.toml             | neoc install             | neoc.toml is not valid TOML: it is nested too deeply |
      | ../tools/neoc.toml    | neoc add file:../tools   | neoc.toml is not valid TOML: it is nested too deeply |
      | ../tools/manifest.json | neoc add file:../tools  | manifest.json is not valid JSON: it is nested too deeply |
      | mods/neoc-tools.toml  | neoc module list mods    | mods/neoc-tools.toml is damaged: it is nested too deeply |

  Scenario: A folder where neoc.lock should be is refused, not crashed on
    Given neoc.toml holds main = "x.luau"
    And the file "neoc.lock/inside" exists
    When I run "neoc install"
    Then it fails saying "neoc.lock is damaged: it is not a file neoc can read"

  Scenario Outline: A file neoc reads that links to a device is refused, not read without end
    Given neoc.toml holds main = "x.luau"
    And "<file>" was replaced by a link to "/dev/zero"
    When I run "<command>"
    Then it fails saying "<file> is damaged: it is not a file neoc can read"

    Examples:
      | file                 | command               |
      | neoc.lock            | neoc install          |
      | mods/neoc-tools.toml | neoc module list mods |

  Scenario: A local native library that links to a device is refused, not read without end
    Given the file "../tools/README" exists
    And "../tools/neoc-tools.dylib" was replaced by a link to "/dev/zero"
    When I run "neoc add file:../tools"
    Then it fails saying "neoc-tools.dylib is not a file neoc can read"

  Scenario: A local path too long for the system is refused, not crashed on
    When I run "neoc add file:../aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    Then it fails saying "File name too long"
