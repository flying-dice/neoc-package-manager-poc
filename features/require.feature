Feature: Require modules the way Lua does, with the dependency tree in front
  As a Lua developer
  I want require to search package.path and package.cpath exactly as Lua does
  And the modules my project depends on to be found before them
  So that everything I know about Lua still holds, and a project adds to it rather than replacing it

  Background:
    Given this machine is aarch64-apple-darwin running neoc 0.2.0

  Scenario: Without a project, a native module is found on package.cpath
    Given a native library "neoc-simd_json.dylib" built for neoc 0.2.0 is in "mods"
    And LUA_CPATH is set to "./mods/neoc-?.dylib"
    When the project's code requires "simd_json", allowing simd_json
    Then it loads "mods/neoc-simd_json.dylib" through package.cpath
    And its entry point is luaopen_simd_json

  Scenario: Lua files on package.path are found before libraries on package.cpath
    Given the file "mods/thing.luau" exists
    And a native library "thing.dylib" built for neoc 0.2.0 is in "mods"
    And LUA_PATH is set to "./mods/?.luau"
    And LUA_CPATH is set to "./mods/?.dylib"
    When the project's code requires "thing"
    Then it loads "mods/thing.luau" through package.path

  Scenario: Dots in a name are folders
    Given the file "format/slug.luau" exists
    When the project's code requires "format.slug"
    Then it loads "format/slug.luau" through package.path

  Scenario: A folder's init.luau is the module of the folder's name
    Given the file "format/init.luau" exists
    When the project's code requires "format"
    Then it loads "format/init.luau" through package.path

  Scenario: Two semicolons in LUA_PATH stand for the default path
    Given the file "helpers.luau" exists
    And LUA_PATH is set to "./lib/?.luau;;"
    When the project's code requires "helpers"
    Then it loads "helpers.luau" through package.path

  Scenario: Everything before a hyphen is left out of the entry point, so versions can sit side by side
    Given a native library "v2-json.dylib" built for neoc 0.2.0 is in "mods"
    And LUA_CPATH is set to "./mods/?.dylib"
    When the project's code requires "v2-json", allowing v2-json
    Then it loads "mods/v2-json.dylib" through package.cpath
    And its entry point is luaopen_json

  Scenario: A submodule with no file of its own is looked for inside its parent's library
    Given a native library "geo.dylib" built for neoc 0.2.0 is in "mods"
    And LUA_CPATH is set to "./mods/?.dylib"
    When the project's code requires "geo.shapes", allowing geo
    Then it loads "mods/geo.dylib" through all-in-one
    And its entry point is luaopen_geo_shapes

  Scenario: A module that is nowhere lists every place it looked
    Given LUA_CPATH is set to "./mods/?.dylib"
    When the project's code requires "missing"
    Then it fails saying "module 'missing' not found: no file './missing.luau' no file './missing/init.luau' no file './mods/missing.dylib'"
    And the fix is "add it to the project (neoc add <source>), or put its file on package.path / package.cpath"

  Scenario: Built-in modules come first, project or not
    Given the file "std:io.luau" exists
    When the project's code requires "std:io"
    Then it is a built-in module

  Scenario Outline: A name that cannot be a module is refused
    When the project's code requires "<name>"
    Then it fails saying "<error>"

    Examples:
      | name       | error                                                        |
      | ../secrets | a module name has no slashes or spaces                       |
      | my mod     | a module name has no slashes or spaces                       |
      | a..b       | a module name cannot start or end with a dot, or have two in a row |
      | .hidden    | a module name cannot start or end with a dot                 |
      | net:http   | unknown namespace 'net:'                                     |

  Scenario: An empty name is refused
    When the project's code requires an empty name
    Then it fails saying "require needs a module name"

  Scenario: In a project, the tree is searched before package.cpath
    Given github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   |
      | v0.1.3 | simd_json | native |
    And I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And a native library "neoc-simd_json.dylib" built for neoc 0.2.0 is in "mods"
    And LUA_CPATH is set to "./mods/neoc-?.dylib"
    When the project's code requires "simd_json"
    Then it loads simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json
    And its entry point is luaopen_simd_json

  Scenario: In a project, my own files are still found on package.path
    Given github:acme/text-utils publishes
      | tag    | module     | kind |
      | v1.0.0 | text_utils | luau |
    And I ran "neoc add github:acme/text-utils"
    And the file "format/slug.luau" exists
    When the project's code requires "format.slug"
    Then it loads "format/slug.luau" through package.path

  Scenario: A Luau module's own files are required by dotted names under its name
    Given github:acme/http-client publishes
      | tag    | module      | kind | files                            |
      | v2.0.1 | http_client | luau | init.luau, util.luau, codec/init.luau |
    And I ran "neoc add github:acme/http-client"
    When the project's code requires "http_client.util"
    Then it loads the Luau file util.luau of http_client 2.0.1

  Scenario: A folder inside a Luau module is required by its name
    Given github:acme/http-client publishes
      | tag    | module      | kind | files                            |
      | v2.0.1 | http_client | luau | init.luau, util.luau, codec/init.luau |
    And I ran "neoc add github:acme/http-client"
    When the project's code requires "http_client.codec"
    Then it loads the Luau file codec/init.luau of http_client 2.0.1

  Scenario: A module owns its name: nothing else can answer for a name under it
    Given github:acme/http-client publishes
      | tag    | module      | kind | files                |
      | v2.0.1 | http_client | luau | init.luau, util.luau |
    And I ran "neoc add github:acme/http-client"
    And the file "http_client/missing.luau" exists
    When the project's code requires "http_client.missing"
    Then it fails saying "http_client 2.0.1 has no module http_client.missing (looked for missing.luau, missing/init.luau in it)"
    And the fix is "http_client's own modules are http_client, http_client.util"

  Scenario: A module whose release lists no files is its init.luau
    Given github:acme/tools publishes
      | tag    | module | kind | files |
      | v1.0.0 | tools  | luau |       |
    And I ran "neoc add github:acme/tools"
    And the file "tools/missing.luau" exists
    When the project's code requires "tools.missing"
    Then it fails saying "tools 1.0.0 has no module tools.missing (looked for missing.luau, missing/init.luau in it)"
    And the fix is "tools's own modules are tools"

  Scenario: A submodule of a native module is an entry point in its library
    Given github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   |
      | v0.1.3 | simd_json | native |
    And I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    When the project's code requires "simd_json.tape"
    Then it loads simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json
    And its entry point is luaopen_simd_json_tape

  Scenario: A hyphenated name is looked up on package.cpath only, as Lua's version convention
    Given github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   |
      | v0.1.3 | simd_json | native |
    And I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And a native library "v1-simd_json.dylib" built for neoc 0.2.0 is in "mods"
    And LUA_CPATH is set to "./mods/?.dylib"
    When the project's code requires "v1-simd_json", allowing v1-simd_json
    Then it loads "mods/v1-simd_json.dylib" through package.cpath
    And its entry point is luaopen_simd_json

  Scenario Outline: Requiring from a module that is not in the tree is refused
    Given github:acme/text-utils publishes
      | tag    | module     | kind |
      | v1.0.0 | text_utils | luau |
    And I ran "neoc add github:acme/text-utils"
    When the code of <caller> requires "text_utils"
    Then it fails saying "no module <caller> in the tree"

    Examples:
      | caller            |
      | nonexistent       |
      | nonexistent@1.0.0 |

  Scenario: Two semicolons in LUA_CPATH add nothing when there is no default
    Given a native library "geo.dylib" built for neoc 0.2.0 is in "mods"
    And LUA_CPATH is set to "./lib/?.dylib;;./mods/?.dylib"
    When the project's code requires "geo", allowing geo
    Then it loads "mods/geo.dylib" through package.cpath

  Scenario: Requiring from a module when there is no project
    When the code of http_client requires "simd_json"
    Then it fails saying "there is no dependency tree here, so there is no module http_client to require from"
