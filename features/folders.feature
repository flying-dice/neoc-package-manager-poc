Feature: Keep modules in a folder on package.cpath, without a project
  As a game developer, or an operator setting up a node
  I want to install modules into a folder that I put on package.path and package.cpath
  So that I can work the way Lua always has: the folder is what there is, and nothing else is needed

  Background:
    Given this machine is aarch64-apple-darwin running neoc 0.2.0
    And github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   |
      | v0.1.5 | simd_json | native |
      | v0.2.1 | simd_json | native |
    And github:acme/http-client publishes
      | tag    | module      | kind | files                | depends on                                           |
      | v2.0.1 | http_client | luau | init.luau, util.luau | simd_json=github:flying-dice/neoc-vnd-simd-json#^0.1 |
    And github:acme/cache publishes
      | tag    | module | kind | depends on                                           |
      | v1.4.0 | cache  | luau | simd_json=github:flying-dice/neoc-vnd-simd-json#^0.2 |

  Scenario: Installing into a folder brings what the module needs, beside a note of where each came from
    When I run "neoc module install github:acme/http-client --into mods"
    Then it succeeds
    And the output says
      """
      Installed http_client 2.0.1 → mods/http_client
      Installed simd_json 0.1.5 → mods/neoc-simd_json.dylib
      Native code runs with your full permissions; allow it when you run: --allow simd_json
      """
    And the folder "mods" holds
      """
      http_client/init.luau
      http_client/util.luau
      neoc-http_client.toml
      neoc-simd_json.dylib
      neoc-simd_json.toml
      """
    And "mods/neoc-simd_json.toml" says source = "github:flying-dice/neoc-vnd-simd-json"
    And there is no neoc.toml

  Scenario: The folder works with nothing but Lua's search paths
    Given I ran "neoc module install github:acme/http-client --into mods"
    And LUA_CPATH is set to "./mods/neoc-?.dylib"
    When the project's code requires "simd_json", allowing simd_json
    Then it loads "mods/neoc-simd_json.dylib" through package.cpath

  Scenario: A Luau module in the folder is found on package.path
    Given I ran "neoc module install github:acme/http-client --into mods"
    And LUA_PATH is set to "./mods/?.luau;./mods/?/init.luau"
    When the project's code requires "http_client.util"
    Then it loads "mods/http_client/util.luau" through package.path

  Scenario: A folder holds one version of each module, as Lua's search paths do
    Given I ran "neoc module install github:acme/http-client --into mods"
    When I run "neoc module install github:acme/cache --into mods"
    Then it fails saying "a folder holds one version of each module, and this needs two versions of simd_json: simd_json 0.1.5 for http_client 2.0.1 simd_json 0.2.1 for cache 1.4.0"
    And the fix is "use a project (neoc.toml), where both can be installed, or update the modules so they agree"

  Scenario: A file neoc did not put in the folder is never overwritten
    Given a native library "neoc-simd_json.dylib" built for neoc 0.2.0 is in "mods"
    When I run "neoc module install github:acme/http-client --into mods"
    Then it fails saying "mods/neoc-simd_json.dylib is already there and neoc did not install it"
    And the fix is "move or delete it, then install again"

  Scenario: A module of the same name from another source is not replaced silently
    Given github:someone-else/simd-json publishes
      | tag    | module    | kind   |
      | v0.1.5 | simd_json | native |
    And I ran "neoc module install github:flying-dice/neoc-vnd-simd-json --into mods"
    When I run "neoc module install github:someone-else/simd-json --into mods"
    Then it fails saying "mods already has simd_json from github:flying-dice/neoc-vnd-simd-json"

  Scenario: Installing a newer version updates the folder and removes what is no longer needed
    Given I ran "neoc module install github:acme/http-client --into mods"
    And github:acme/http-client publishes
      | tag    | module      | kind | files     |
      | v2.1.0 | http_client | luau | init.luau |
    When I run "neoc module install github:acme/http-client#^2.1 --into mods"
    Then it succeeds
    And the output says
      """
      Removed simd_json 0.1.5 (nothing needs it now)
      Updated http_client 2.1.0 (was 2.0.1) → mods/http_client
      """
    And the folder "mods" holds
      """
      http_client/init.luau
      neoc-http_client.toml
      """

  Scenario: Installing what is already there changes nothing
    Given I ran "neoc module install github:acme/http-client --into mods"
    When I run "neoc module install github:acme/http-client --into mods"
    Then it succeeds
    And the output does not mention "Installed"
    And nothing was downloaded

  Scenario: Installing a second module keeps the first
    Given github:acme/text-utils publishes
      | tag    | module     | kind |
      | v1.0.0 | text_utils | luau |
    And I ran "neoc module install github:acme/http-client --into mods"
    When I run "neoc module install github:acme/text-utils --into mods"
    Then it succeeds
    And the output says
      """
      Installed text_utils 1.0.0 → mods/text_utils
      """
    And the output does not mention "http_client"

  Scenario: Listing a folder says what each module is and why it is there
    Given I ran "neoc module install github:acme/http-client --into mods"
    And the file "mods/legacy.luau" exists
    When I run "neoc module list mods"
    Then it succeeds
    And the output says
      """
      http_client 2.0.1  github:acme/http-client  luau  requested
      simd_json 0.1.5  github:flying-dice/neoc-vnd-simd-json  native  needed by http_client
      legacy.luau  unmanaged (not installed by neoc)
      """

  Scenario: Listing an empty folder
    Given the file "mods/readme.txt" exists
    When I run "neoc module list mods"
    Then it succeeds
    And the output says
      """
      No modules
      """

  Scenario: Listing a folder that is not there
    When I run "neoc module list mods"
    Then it fails saying "mods is not a folder"

  Scenario: A source with several modules needs to be told which one to install
    Given github:acme/formats publishes
      | tag    | module | kind |
      | v1.0.0 | json   | luau |
      | v1.0.0 | yaml   | luau |
    When I run "neoc module install github:acme/formats --into mods"
    Then it fails saying "github:acme/formats has several modules: json, yaml"
    And the fix is "add --module json"

  Scenario: A source with nothing to install says so
    Given github:acme/tools publishes
      | tag     | module | kind | version |
      | nightly | tools  | luau | 1.0.0   |
    When I run "neoc module install github:acme/tools --into mods"
    Then it fails saying "github:acme/tools has no modules to install"
    And there is no file "mods"

  Scenario: A folder becomes a project, with the modules I asked for and not what they brought in
    Given I ran "neoc module install github:acme/http-client --into mods"
    When I run "neoc init --from mods"
    Then it succeeds
    And the output says
      """
      Found 2 module(s) in mods; wrote neoc.toml with:
        http_client = "github:acme/http-client#^2.0.1"
      Next: neoc install
      """
    And neoc.toml is
      """
      [dependencies]
      http_client = "github:acme/http-client#^2.0.1"
      """

  Scenario: A folder with a native module I asked for points at how to allow it
    Given I ran "neoc module install github:flying-dice/neoc-vnd-simd-json#^0.1 --into mods"
    And the file "mods/legacy.luau" exists
    When I run "neoc init --from mods"
    Then it succeeds
    And the output says
      """
      simd_json = "github:flying-dice/neoc-vnd-simd-json#^0.1"
      note: mods/legacy.luau was not installed by neoc, so neoc.toml cannot say where it came from
      Next: neoc install; allow native modules with neoc add <source> (simd_json)
      """

  Scenario: A folder of files neoc did not install cannot become a project
    Given the file "mods/legacy.luau" exists
    When I run "neoc init --from mods"
    Then it fails saying "mods has no modules installed by neoc"

  Scenario: A project is not started over an existing one
    Given neoc.toml contains
      """
      main = "main.luau"
      """
    When I run "neoc init --from mods"
    Then it fails saying "neoc.toml already exists here"

  Scenario: What a module needs is noted with its own source, whatever kind of source it is
    Given the https folder https://cdn.example.com/neoc/helper/1.0.0/ holds
      | module | kind | version |
      | helper | luau | 1.0.0   |
    And github:acme/pinned publishes
      | tag    | module | kind | depends on                                        |
      | v1.0.0 | pinned | luau | helper=https://cdn.example.com/neoc/helper/1.0.0/ |
    When I run "neoc module install github:acme/pinned --into mods"
    Then it succeeds
    And "mods/neoc-helper.toml" says spec = "https://cdn.example.com/neoc/helper/1.0.0/"

  Scenario: A local module and what it needs can be installed into a folder
    Given a Luau module tools with the files init.luau is in "../tools"
    And a Luau module helpers with the files init.luau is in "../helpers"
    And the module in "../tools" depends on helpers = "file:../helpers"
    When I run "neoc module install file:../tools --into mods"
    Then it succeeds
    And the folder "mods" holds
      """
      helpers/init.luau
      neoc-helpers.toml
      neoc-tools.toml
      tools/init.luau
      """

  Scenario: A local module brings only its Luau files into a folder, and installing again puts back a changed one
    Given a Luau module tools with the files init.luau, util.luau, .Complete/x.luau is in "../tools"
    And the file "../tools/README.md" exists
    And I ran "neoc module install file:../tools --into mods"
    And someone edited "mods/tools/util.luau", replacing "util.luau" with "util.luau, edited by hand"
    When I run "neoc module install file:../tools --into mods"
    Then it succeeds
    And the folder "mods" holds
      """
      neoc-tools.toml
      tools/init.luau
      tools/util.luau
      """
    And the file "mods/tools/util.luau" no longer says "edited by hand"

  Scenario: A file neoc did not put in the folder is never replaced by a module's folder
    Given github:acme/tools publishes
      | tag    | module | kind |
      | v1.0.0 | tools  | luau |
    And the file "mods/tools" exists
    When I run "neoc module install github:acme/tools --into mods"
    Then it fails saying "mods/tools is already there and neoc did not install it"
    And the file "mods/tools" is still there

  Scenario: Installing again puts back a file that was removed from the folder
    Given I ran "neoc module install github:acme/http-client --into mods"
    And the file "mods/http_client/util.luau" was deleted
    When I run "neoc module install github:acme/http-client --into mods"
    Then it succeeds
    And the output says
      """
      Repaired http_client 2.0.1 → mods/http_client
      """
    And the folder "mods" holds
      """
      http_client/init.luau
      http_client/util.luau
      neoc-http_client.toml
      neoc-simd_json.dylib
      neoc-simd_json.toml
      """

  Scenario: Installing again puts back a library that was changed in the folder
    Given I ran "neoc module install github:flying-dice/neoc-vnd-simd-json#=0.2.1 --into mods"
    And the file "mods/neoc-simd_json.dylib" exists
    When I run "neoc module install github:flying-dice/neoc-vnd-simd-json#=0.2.1 --into mods"
    Then it succeeds
    And the output says
      """
      Repaired simd_json 0.2.1 → mods/neoc-simd_json.dylib
      """

  Scenario: Installing again puts back a Luau file that was changed in the folder
    Given I ran "neoc module install github:acme/http-client --into mods"
    And someone edited "mods/http_client/util.luau", replacing "util.luau" with "util.luau, edited by hand"
    When I run "neoc module install github:acme/http-client --into mods"
    Then it succeeds
    And the output says
      """
      Repaired http_client 2.0.1 → mods/http_client
      """
    And the file "mods/http_client/util.luau" no longer says "edited by hand"

  Scenario: Installing again puts back the init.luau of a module whose release lists no files
    Given github:acme/tools publishes
      | tag    | module | kind | files |
      | v1.0.0 | tools  | luau |       |
    And I ran "neoc module install github:acme/tools --into mods"
    And someone edited "mods/tools/init.luau", replacing "init.luau" with "init.luau, edited by hand"
    When I run "neoc module install github:acme/tools --into mods"
    Then it succeeds
    And the output says
      """
      Repaired tools 1.0.0 → mods/tools
      """
    And the file "mods/tools/init.luau" no longer says "edited by hand"

  Scenario: Installing again replaces a module's folder that was swapped for a link, even with the same files behind it
    Given github:acme/tools publishes
      | tag    | module | kind | files                 |
      | v1.0.0 | tools  | luau | init.luau, lib/a.luau |
    And I ran "neoc module install github:acme/tools --into mods"
    And the folder "mods/tools/lib" was moved to "shared/lib"
    And "mods/tools/lib" was replaced by a link to "../../shared/lib"
    When I run "neoc module install github:acme/tools --into mods"
    Then it succeeds
    And the output says
      """
      Repaired tools 1.0.0 → mods/tools
      """
    And "mods/tools/lib" is not a link
    And the file "shared/lib/a.luau" is still there

  Scenario: A module that turns from Luau into native code leaves no Luau files to shadow its library
    Given github:acme/tools publishes
      | tag    | module | kind   |
      | v1.0.0 | tools  | luau   |
      | v2.0.0 | tools  | native |
    And I ran "neoc module install github:acme/tools#=1.0.0 --into mods"
    When I run "neoc module install github:acme/tools#^2 --into mods"
    Then it succeeds
    And the folder "mods" holds
      """
      neoc-tools.dylib
      neoc-tools.toml
      """

  Scenario: A library installed into a folder can be read by everyone
    When I run "neoc module install github:flying-dice/neoc-vnd-simd-json#=0.2.1 --into mods"
    Then it succeeds
    And "mods/neoc-simd_json.dylib" can be read by everyone

