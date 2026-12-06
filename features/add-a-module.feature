Feature: Add a module to a project
  As a developer
  I want to add a module by giving its full source
  So that my code can require it and my teammates get exactly the same module

  Background:
    Given this machine is aarch64-apple-darwin running neoc 0.2.0
    And github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   |
      | v0.1.2 | simd_json | native |
      | v0.1.3 | simd_json | native |

  Scenario: Adding a native module asks once, then writes neoc.toml and neoc.lock
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json" and answer "y"
    Then it succeeds
    And the output says
      """
      This adds native code, which runs with your full permissions:
        simd_json  github:flying-dice/neoc-vnd-simd-json  (needed by your project)
      Wrote neoc.toml
      Added simd_json 0.1.3 (native) from github:flying-dice/neoc-vnd-simd-json
      """
    And neoc.toml is
      """
      allow = ["simd_json"]

      [dependencies]
      simd_json = "github:flying-dice/neoc-vnd-simd-json#^0.1.3"
      """
    And neoc.lock has simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json
    And neoc.lock records the permission for simd_json as github:flying-dice/neoc-vnd-simd-json

  Scenario: A range I give is kept exactly as I wrote it
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json#~0.1.2 --yes"
    Then it succeeds
    And neoc.toml is
      """
      allow = ["simd_json"]

      [dependencies]
      simd_json = "github:flying-dice/neoc-vnd-simd-json#~0.1.2"
      """
    And neoc.lock has simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json

  Scenario: The require name is the name the module exports, not something I choose
    Given github:acme/fast-json-rs publishes
      | tag    | module    | kind   |
      | v1.0.0 | fast_json | native |
    When I run "neoc add github:acme/fast-json-rs --yes"
    Then it succeeds
    And the output mentions "Added fast_json 1.0.0 (native) from github:acme/fast-json-rs"
    And neoc.toml is
      """
      allow = ["fast_json"]

      [dependencies]
      fast_json = "github:acme/fast-json-rs#^1.0.0"
      """

  Scenario: A Luau module needs no permission
    Given github:acme/text-utils publishes
      | tag    | module     | kind |
      | v1.0.0 | text_utils | luau |
    When I run "neoc add github:acme/text-utils"
    Then it succeeds
    And the output does not mention "native code"
    And neoc.toml is
      """
      [dependencies]
      text_utils = "github:acme/text-utils#^1.0.0"
      """

  Scenario: Saying no changes nothing
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json" and answer "n"
    Then it fails saying "not allowed; nothing was changed"
    And there is no neoc.toml

  Scenario: Without a terminal to ask at, neoc refuses rather than guessing
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json"
    Then it fails saying "there is no terminal to ask at; nothing was changed"
    And the fix is "run it at a terminal, or pass --yes"
    And there is no neoc.toml

  Scenario: Adding a module that is already there says so and changes nothing
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json"
    Then it succeeds
    And the output mentions "simd_json is already a dependency (github:flying-dice/neoc-vnd-simd-json#^0.1.3)"
    And neoc.toml is unchanged
    And neoc.lock is unchanged

  Scenario: Adding it again with a range changes the range
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json#=0.1.2"
    Then it succeeds
    And the output mentions "Updated simd_json 0.1.3 → 0.1.2 (github:flying-dice/neoc-vnd-simd-json#=0.1.2)"
    And neoc.lock has simd_json 0.1.2 from github:flying-dice/neoc-vnd-simd-json

  Scenario: A second module with the same name from another source is refused
    Given github:someone-else/simd-json publishes
      | tag    | module    | kind   |
      | v9.0.0 | simd_json | native |
    And I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    When I run "neoc add github:someone-else/simd-json --yes"
    Then it fails saying "simd_json is already github:flying-dice/neoc-vnd-simd-json; a project has one module of each name"
    And the fix is "neoc remove simd_json first if you mean to replace it"
    And neoc.toml is unchanged

  Scenario: A source with several modules needs to be told which one
    Given github:acme/formats publishes
      | tag    | module | kind |
      | v1.0.0 | json   | luau |
      | v1.0.0 | yaml   | luau |
    When I run "neoc add github:acme/formats"
    Then it fails saying "github:acme/formats has several modules: json, yaml"
    And the fix is "choose one: neoc add github:acme/formats --module json"

  Scenario: A tag that is not a module release offers no module to choose from
    Given github:acme/tools publishes
      | tag     | module | kind | version |
      | v1.0.0  | tools  | luau | 1.0.0   |
      | nightly | extras | luau | 1.1.0   |
    When I run "neoc add github:acme/tools"
    Then it succeeds
    And neoc.toml is
      """
      [dependencies]
      tools = "github:acme/tools#^1.0.0"
      """

  Scenario: A release skipped because its tag names another module offers nothing to choose from
    Given github:acme/tools publishes
      | tag          | module | kind |
      | v1.0.0       | tools  | luau |
      | tools-v1.1.0 | tools  | luau |
      | tools-v1.1.0 | extras | luau |
    When I run "neoc add github:acme/tools"
    Then it succeeds
    And neoc.toml is
      """
      [dependencies]
      tools = "github:acme/tools#^1.0.0"
      """

  Scenario: A module whose name is not a Lua name is never added
    Given github:acme/text publishes
      | tag    | module     | kind |
      | v1.0.0 | text-utils | luau |
    When I run "neoc add github:acme/text"
    Then it fails saying "github:acme/text has no modules to add"
    And there is no neoc.toml

  Scenario: Choosing one module of several
    Given github:acme/formats publishes
      | tag    | module | kind |
      | v1.0.0 | json   | luau |
      | v1.0.0 | yaml   | luau |
    When I run "neoc add github:acme/formats --module yaml"
    Then it succeeds
    And neoc.toml is
      """
      [dependencies]
      yaml = "github:acme/formats#^1.0.0"
      """

  Scenario: Choosing a module the source does not have
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json --module toml"
    Then it fails saying "github:flying-dice/neoc-vnd-simd-json has no module toml (it has: simd_json)"

  Scenario: neoc add uses the project's neoc.toml from a folder below it
    Given neoc.toml contains
      """
      main = "src/main.luau"
      """
    And I am in the folder "src/deep"
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    Then it succeeds
    And neoc.toml is
      """
      main = "src/main.luau"
      allow = ["simd_json"]

      [dependencies]
      simd_json = "github:flying-dice/neoc-vnd-simd-json#^0.1.3"
      """

  Scenario: neoc add keeps what else is in neoc.toml, comments included
    Given neoc.toml contains
      """
      # my game
      main = "src/main.luau"
      allow = ["std:io"]

      [dependencies]
      # text helpers
      text_utils = "github:acme/text-utils#^1.0"

      [settings]
      colour = "blue"
      """
    And github:acme/text-utils publishes
      | tag    | module     | kind |
      | v1.0.0 | text_utils | luau |
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    Then it succeeds
    And neoc.toml is
      """
      # my game
      main = "src/main.luau"
      allow = ["std:io", "simd_json"]

      [dependencies]
      # text helpers
      text_utils = "github:acme/text-utils#^1.0"
      simd_json = "github:flying-dice/neoc-vnd-simd-json#^0.1.3"

      [settings]
      colour = "blue"
      """

  Scenario: neoc add keeps a comment that holds a bracket, and what follows it
    Given neoc.toml contains
      """
      allow = [] # [permissions
      main = "src/main.luau"
      """
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    Then it succeeds
    And neoc.toml is
      """
      allow = ["simd_json"] # [permissions
      main = "src/main.luau"

      [dependencies]
      simd_json = "github:flying-dice/neoc-vnd-simd-json#^0.1.3"
      """

  Scenario: Adding a module again replaces its entry when the name is written in quotes
    Given neoc.toml contains
      """
      [dependencies]
      "simd_json" = "github:flying-dice/neoc-vnd-simd-json#^0.1.2"
      """
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json#~0.1.3 --yes"
    Then it succeeds
    And neoc.toml is
      """
      allow = ["simd_json"]

      [dependencies]
      "simd_json" = "github:flying-dice/neoc-vnd-simd-json#~0.1.3"
      """

  Scenario: A dependency written as a table is refused with the string form to use
    Given neoc.toml contains
      """
      [dependencies]
      simd_json = { source = "github:flying-dice/neoc-vnd-simd-json" }
      """
    When I run "neoc install"
    Then it fails saying "dependency simd_json is a table; a dependency is one string holding its full source"

  Scenario: A dependency key that is not a module name is refused
    Given neoc.toml contains
      """
      [dependencies]
      simd-json = "github:flying-dice/neoc-vnd-simd-json"
      """
    When I run "neoc install"
    Then it fails saying "'simd-json' cannot be a dependency's name: it must be the module's name, a Lua identifier"

  Scenario Outline: A malformed neoc.toml is refused, naming the problem
    Given neoc.toml holds <toml>
    When I run "neoc install"
    Then it fails saying "<error>"

    Examples:
      | toml                                        | error                                                       |
      | dependencies = "simd_json"                  | dependencies must be a table, [dependencies]                |
      | dependencies = { simd_json = 1 }            | dependency simd_json must be a string                       |
      | dependencies = { simd_json = "simd_json" }  | dependency simd_json: 'simd_json' is a bare name            |
      | allow = "simd_json"                         | allow must be a list of module names                        |
      | mirrors = "https://mirror.example.com/"     | mirrors must be a table                                     |
      | [dependencies                               | is not valid TOML                                           |

  Scenario: Dependencies written as an inline table can be read but not edited
    Given neoc.toml contains
      """
      dependencies = { simd_json = "github:flying-dice/neoc-vnd-simd-json#^0.1" }
      """
    And github:acme/text-utils publishes
      | tag    | module     | kind |
      | v1.0.0 | text_utils | luau |
    When I run "neoc add github:acme/text-utils --yes"
    Then it fails saying "neoc can only edit dependencies written as a [dependencies] table"
    And neoc.toml is unchanged

  Scenario: An allow list over several lines is kept, as one line
    Given neoc.toml contains
      """
      allow = [
        "std:io",
        "std:fs",
      ]
      """
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    Then it succeeds
    And neoc.toml is
      """
      allow = ["std:io", "std:fs", "simd_json"]

      [dependencies]
      simd_json = "github:flying-dice/neoc-vnd-simd-json#^0.1.3"
      """

  Scenario: A new range that keeps the same version just changes neoc.toml
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json#~0.1.3"
    Then it succeeds
    And the output mentions "Changed simd_json to github:flying-dice/neoc-vnd-simd-json#~0.1.3"
    And neoc.lock has simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json

  Scenario: A source with releases but no modules
    Given github:acme/empty publishes
      | tag    | module |
      | v1.0.0 |        |
    When I run "neoc add github:acme/empty"
    Then it fails saying "github:acme/empty has no modules to add"
