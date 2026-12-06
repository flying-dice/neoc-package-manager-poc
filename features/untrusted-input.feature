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

