Feature: Share one copy of a module across the tree, and two only when they are incompatible
  As a developer whose modules depend on modules
  I want compatible requirements to share one version, and incompatible ones to each get their own
  So that I am never stuck waiting for every author to agree, and never carry needless copies

  Background:
    Given this machine is aarch64-apple-darwin running neoc 0.2.0
    And github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   |
      | v0.1.2 | simd_json | native |
      | v0.1.5 | simd_json | native |
      | v0.2.1 | simd_json | native |
    And github:acme/http-client publishes
      | tag    | module      | kind | files                | depends on                                             |
      | v2.0.1 | http_client | luau | init.luau, util.luau | simd_json=github:flying-dice/neoc-vnd-simd-json#^0.1.2 |
    And github:acme/jobs publishes
      | tag    | module | kind | depends on                                             |
      | v1.0.0 | jobs   | luau | simd_json=github:flying-dice/neoc-vnd-simd-json#^0.1.5 |
    And github:acme/cache publishes
      | tag    | module | kind | depends on                                           |
      | v1.4.0 | cache  | luau | simd_json=github:flying-dice/neoc-vnd-simd-json#^0.2 |

  Scenario: Adding a module brings what it needs, asking once about its native code
    When I run "neoc add github:acme/http-client" and answer "y"
    Then it succeeds
    And the output says
      """
      This adds native code, which runs with your full permissions:
        simd_json  github:flying-dice/neoc-vnd-simd-json  (needed by http_client 2.0.1)
      Added http_client 2.0.1 (luau) from github:acme/http-client
        └─ simd_json 0.1.5 (native)  needed by http_client 2.0.1
      """
    And neoc.toml is
      """
      allow = ["simd_json"]

      [dependencies]
      http_client = "github:acme/http-client#^2.0.1"
      """

  Scenario: Compatible requirements share one version: the newest that satisfies them all
    Given I ran "neoc add github:acme/http-client --yes"
    When I run "neoc add github:acme/jobs"
    Then it succeeds
    And neoc.lock has simd_json at 0.1.5

  Scenario: Incompatible requirements get one copy each
    Given I ran "neoc add github:acme/http-client --yes"
    When I run "neoc add github:acme/cache --yes"
    Then it succeeds
    And neoc.lock has simd_json at 0.1.5, 0.2.1

  Scenario: Each module gets the version it asked for
    Given I ran "neoc add github:acme/http-client --yes"
    And I ran "neoc add github:acme/cache --yes"
    When the code of cache requires "simd_json"
    Then it loads simd_json 0.2.1 from github:flying-dice/neoc-vnd-simd-json

  Scenario: Each module gets the version it asked for, whichever asks first
    Given I ran "neoc add github:acme/http-client --yes"
    And I ran "neoc add github:acme/cache --yes"
    When the code of http_client requires "simd_json"
    Then it loads simd_json 0.1.5 from github:flying-dice/neoc-vnd-simd-json

  Scenario: My code can require a module that something else brought in
    Given I ran "neoc add github:acme/http-client --yes"
    When the project's code requires "simd_json"
    Then it loads simd_json 0.1.5 from github:flying-dice/neoc-vnd-simd-json

  Scenario: With two versions installed, my code has to say which it wants
    Given I ran "neoc add github:acme/http-client --yes"
    And I ran "neoc add github:acme/cache --yes"
    When the project's code requires "simd_json"
    Then it fails saying "more than one version of simd_json is installed (simd_json 0.1.5, simd_json 0.2.1) and your project does not declare which it needs"
    And the fix is "add it to neoc.toml to choose one: neoc add github:flying-dice/neoc-vnd-simd-json"

  Scenario: Declaring it in neoc.toml decides which version my code gets
    Given I ran "neoc add github:acme/http-client --yes"
    And I ran "neoc add github:acme/cache --yes"
    And I ran "neoc add github:flying-dice/neoc-vnd-simd-json#^0.2 --yes"
    When the project's code requires "simd_json"
    Then it loads simd_json 0.2.1 from github:flying-dice/neoc-vnd-simd-json

  Scenario: My own range joins the others when it is compatible
    Given I ran "neoc add github:acme/http-client --yes"
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json#^0.1"
    Then it succeeds
    And neoc.lock has simd_json at 0.1.5

  Scenario: Compatible requirements that do not overlap cannot be met
    Given github:acme/strict publishes
      | tag    | module | kind | depends on                                             |
      | v1.0.0 | strict | luau | simd_json=github:flying-dice/neoc-vnd-simd-json#=0.1.2 |
    And I ran "neoc add github:acme/jobs --yes"
    When I run "neoc add github:acme/strict"
    Then it fails saying "simd_json (github:flying-dice/neoc-vnd-simd-json) can't satisfy every requirement on 0.1.x at once: jobs 1.0.0 needs ^0.1.5 strict 1.0.0 needs =0.1.2"
    And the fix is "update the modules that require it, so their ranges overlap"
    And neoc.toml is unchanged
    And neoc.lock is unchanged

  Scenario: When my own range is part of the conflict, the fix points at neoc.toml
    Given I ran "neoc add github:acme/jobs --yes"
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json#=0.1.2 --yes"
    Then it fails saying "can't satisfy every requirement on 0.1.x at once"
    And the fix is "change simd_json's range in neoc.toml so it overlaps the others"

  Scenario: An older version of a module is chosen when the newest cannot fit
    Given github:acme/reporter publishes
      | tag    | module   | kind | depends on                                             |
      | v1.0.0 | reporter | luau | simd_json=github:flying-dice/neoc-vnd-simd-json#^0.1   |
      | v1.1.0 | reporter | luau | simd_json=github:flying-dice/neoc-vnd-simd-json#=0.1.2 |
    And I ran "neoc add github:acme/jobs --yes"
    When I run "neoc add github:acme/reporter#^1"
    Then it succeeds
    And neoc.lock has reporter 1.0.0 from github:acme/reporter
    And neoc.lock has simd_json at 0.1.5

  Scenario: Two different modules with the same name cannot both be in the tree
    Given github:other/json publishes
      | tag    | module | kind |
      | v1.0.0 | json   | luau |
    And github:acme/json publishes
      | tag    | module | kind |
      | v1.0.0 | json   | luau |
    And github:acme/api publishes
      | tag    | module | kind | depends on              |
      | v1.0.0 | api    | luau | json=github:other/json  |
    And I ran "neoc add github:acme/json"
    When I run "neoc add github:acme/api"
    Then it fails saying "two different modules are called json: github:other/json (needed by api 1.0.0) github:acme/json (needed by your project)"

  Scenario: A dependency must name a module the source has, however much of the tree is already settled
    Given github:acme/broken publishes
      | tag    | module | kind | depends on                                        |
      | v1.0.0 | broken | luau | simdjson=github:flying-dice/neoc-vnd-simd-json    |
    And I ran "neoc add github:acme/http-client --yes"
    And I ran "neoc add github:acme/jobs"
    When I run "neoc add github:acme/broken"
    Then it fails saying "github:flying-dice/neoc-vnd-simd-json has no module named simdjson (it has: simd_json)"
    And the fix is "a dependency's name must be the name of the module it means"

  Scenario: Modules that require each other in a circle are refused
    Given github:acme/ping publishes
      | tag    | module | kind | depends on             |
      | v1.0.0 | ping   | luau | pong=github:acme/pong  |
    And github:acme/pong publishes
      | tag    | module | kind | depends on             |
      | v1.0.0 | pong   | luau | ping=github:acme/ping  |
    When I run "neoc add github:acme/ping"
    Then it fails saying "modules depend on each other in a circle: ping 1.0.0 → pong 1.0.0 → ping 1.0.0"

  Scenario: A circle in the newest versions makes neoc try older ones
    Given github:acme/a publishes
      | tag    | module | kind | depends on         |
      | v1.0.0 | a      | luau |                    |
      | v1.1.0 | a      | luau | b=github:acme/b#^1 |
    And github:acme/b publishes
      | tag    | module | kind | depends on         |
      | v1.0.0 | b      | luau | a=github:acme/a#^1 |
    When I run "neoc add github:acme/a#^1"
    Then it succeeds
    And neoc.lock has a at 1.0.0
    And neoc.lock does not have b

  Scenario: A module that depends on itself is refused
    Given github:acme/ouroboros publishes
      | tag    | module    | kind | depends on                       |
      | v1.0.0 | ouroboros | luau | ouroboros=github:acme/ouroboros  |
    When I run "neoc add github:acme/ouroboros"
    Then it fails saying "ouroboros 1.0.0 (github:acme/ouroboros) depends on itself"

  Scenario: A module with a broken dependency is reported, not guessed at
    Given github:acme/sloppy publishes
      | tag    | module | kind | depends on        |
      | v1.0.0 | sloppy | luau | helper=acme/helper |
    When I run "neoc add github:acme/sloppy"
    Then it fails saying "sloppy 1.0.0 (github:acme/sloppy) has a broken dependency helper: 'acme/helper'"

  Scenario: A module's dependency carrying credentials is reported without printing them
    Given github:acme/sloppy publishes
      | tag    | module | kind | depends on                                                |
      | v1.0.0 | sloppy | luau | helper=https://me:Secret-Marker-7@cdn.example.com/neoc/x/ |
    When I run "neoc add github:acme/sloppy"
    Then it fails saying "has a broken dependency helper: 'https://***@cdn.example.com/neoc/x/' contains credentials"
    And nothing neoc printed shows "Secret-Marker-7"

  Scenario: A module depending on a fixed https address is noted
    Given the https folder https://cdn.example.com/neoc/helper/1.0.0/ holds
      | module | kind | version |
      | helper | luau | 1.0.0   |
    And github:acme/pinned publishes
      | tag    | module | kind | depends on                                           |
      | v1.0.0 | pinned | luau | helper=https://cdn.example.com/neoc/helper/1.0.0/    |
    When I run "neoc add github:acme/pinned"
    Then it succeeds
    And the output mentions "note: pinned 1.0.0 depends on helper at a fixed https: address; it cannot move with version ranges"

  Scenario: Code inside a module installed twice has to say which copy it is
    Given I ran "neoc add github:acme/http-client --yes"
    And I ran "neoc add github:acme/cache --yes"
    When the code of simd_json requires "simd_json.tape"
    Then it fails saying "simd_json is in the tree more than once (simd_json 0.1.5, simd_json 0.2.1)"
    And the fix is "say which: --from simd_json@0.1.5"

  Scenario: A module's own submodules are its own, even when another version is installed
    Given I ran "neoc add github:acme/http-client --yes"
    And I ran "neoc add github:acme/cache --yes"
    When the code of simd_json@0.2.1 requires "simd_json.tape"
    Then it loads simd_json 0.2.1 from github:flying-dice/neoc-vnd-simd-json
    And its entry point is luaopen_simd_json_tape

  Scenario: A published module whose dependency is not a module name is reported
    Given github:acme/sloppy publishes
      | tag    | module | kind | depends on                                       |
      | v1.0.0 | sloppy | luau | simd-json=github:flying-dice/neoc-vnd-simd-json  |
    When I run "neoc add github:acme/sloppy"
    Then it fails saying "sloppy 1.0.0 (github:acme/sloppy) declares a dependency called 'simd-json', which is not a module name"

  Scenario: A tree too tangled to resolve gives up with advice instead of running forever
    Given github:acme/reporter publishes
      | tag    | module   | kind | depends on                                             |
      | v1.0.0 | reporter | luau | simd_json=github:flying-dice/neoc-vnd-simd-json#^0.1   |
      | v1.1.0 | reporter | luau | simd_json=github:flying-dice/neoc-vnd-simd-json#=0.1.2 |
    And I ran "neoc add github:acme/jobs --yes"
    And NEOC_RESOLVE_LIMIT is set to "3"
    When I run "neoc add github:acme/reporter#^1"
    Then it fails saying "gave up after trying 3 combinations: the version ranges in this tree conflict in too many ways"
    And the fix is "narrow the ranges in neoc.toml, or update the modules with the oldest ranges"
