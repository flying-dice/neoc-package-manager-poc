Feature: Update, remove and inspect a project's modules
  As a developer
  I want to move to newer versions when I choose, remove what I no longer use, and see why something is there
  So that the tree changes only when I ask, and I can always explain it

  Background:
    Given this machine is aarch64-apple-darwin running neoc 0.2.0
    And github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   |
      | v0.1.3 | simd_json | native |
    And github:acme/http-client publishes
      | tag    | module      | kind | depends on                                           |
      | v2.0.1 | http_client | luau | simd_json=github:flying-dice/neoc-vnd-simd-json#^0.1 |
    And github:acme/jobs publishes
      | tag    | module | kind | depends on                                           |
      | v1.0.0 | jobs   | luau | simd_json=github:flying-dice/neoc-vnd-simd-json#^0.1 |

  Scenario: neoc update moves to the newest versions the ranges allow
    Given I ran "neoc add github:acme/http-client --yes"
    And github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   |
      | v0.1.5 | simd_json | native |
      | v0.2.0 | simd_json | native |
    When I run "neoc update"
    Then it succeeds
    And the output says
      """
      Updated simd_json 0.1.3 → 0.1.5
      """
    And neoc.toml is unchanged

  Scenario: neoc update with nothing newer says so
    Given I ran "neoc add github:acme/http-client --yes"
    When I run "neoc update"
    Then it succeeds
    And the output says
      """
      Everything is up to date
      """
    And neoc.lock is unchanged

  Scenario: Updating one module leaves the others where they are
    Given I ran "neoc add github:acme/http-client --yes"
    And github:acme/http-client publishes
      | tag    | module      | kind | depends on                                           |
      | v2.0.2 | http_client | luau | simd_json=github:flying-dice/neoc-vnd-simd-json#^0.1 |
    And github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   |
      | v0.1.5 | simd_json | native |
    When I run "neoc update simd_json"
    Then it succeeds
    And neoc.lock has simd_json 0.1.5 from github:flying-dice/neoc-vnd-simd-json
    And neoc.lock has http_client 2.0.1 from github:acme/http-client

  Scenario: Updating a module that is not in the tree
    Given I ran "neoc add github:acme/http-client --yes"
    When I run "neoc update toml"
    Then it fails saying "toml is not in this project's tree"

  Scenario: An update that would bring in new native code asks first
    Given I ran "neoc add github:acme/http-client --yes"
    And github:acme/fast-hash publishes
      | tag    | module    | kind   |
      | v1.0.0 | fast_hash | native |
    And github:acme/http-client publishes
      | tag    | module      | kind | depends on                                                                                |
      | v2.1.0 | http_client | luau | simd_json=github:flying-dice/neoc-vnd-simd-json#^0.1; fast_hash=github:acme/fast-hash#^1 |
    When I run "neoc update"
    Then it fails saying "there is no terminal to ask at; nothing was changed"
    And the output says
      """
      This adds native code, which runs with your full permissions:
        fast_hash  github:acme/fast-hash  (needed by http_client 2.1.0)
      """
    And neoc.lock is unchanged
    And neoc.toml is unchanged

  Scenario: Agreeing to an update's new native code allows it
    Given I ran "neoc add github:acme/http-client --yes"
    And github:acme/fast-hash publishes
      | tag    | module    | kind   |
      | v1.0.0 | fast_hash | native |
    And github:acme/http-client publishes
      | tag    | module      | kind | depends on                                                                                |
      | v2.1.0 | http_client | luau | simd_json=github:flying-dice/neoc-vnd-simd-json#^0.1; fast_hash=github:acme/fast-hash#^1 |
    When I run "neoc update" and answer "y"
    Then it succeeds
    And the output says
      """
      Updated http_client 2.0.1 → 2.1.0
      Added fast_hash 1.0.0 (native)
      """
    And neoc.lock records the permission for fast_hash as github:acme/fast-hash

  Scenario: An update that drops a native helper removes the permission neoc gave it, and keeps mine
    Given neoc.toml contains
      """
      allow = ["std:io"]
      """
    And I ran "neoc add github:acme/http-client --yes"
    And github:acme/http-client publishes
      | tag    | module      | kind |
      | v2.1.0 | http_client | luau |
    When I run "neoc update"
    Then it succeeds
    And the output says
      """
      Updated http_client 2.0.1 → 2.1.0
      Removed simd_json 0.1.3, and its permission
      """
    And neoc.toml is
      """
      allow = ["std:io"]

      [dependencies]
      http_client = "github:acme/http-client#^2.0.1"
      """
    And neoc.lock records no permission for simd_json

  Scenario: Adding a module again with a range that no longer needs a native helper removes the helper's permission
    Given I ran "neoc add github:acme/http-client --yes"
    And github:acme/http-client publishes
      | tag    | module      | kind |
      | v2.1.0 | http_client | luau |
    When I run "neoc add github:acme/http-client#^2.1"
    Then it succeeds
    And the output says
      """
      Updated http_client 2.0.1 → 2.1.0 (github:acme/http-client#^2.1)
      Removed the permission for simd_json (nothing needs it now)
      """
    And neoc.toml is
      """
      [dependencies]
      http_client = "github:acme/http-client#^2.1"
      """

  Scenario: Editing neoc.toml so a native module is no longer needed removes its permission on the next install
    Given github:acme/text-utils publishes
      | tag    | module     | kind |
      | v1.0.0 | text_utils | luau |
    And I ran "neoc add github:acme/http-client --yes"
    And neoc.toml contains
      """
      allow = ["simd_json"]

      [dependencies]
      text_utils = "github:acme/text-utils#^1"
      """
    When I run "neoc install"
    Then it succeeds
    And neoc.toml is
      """
      [dependencies]
      text_utils = "github:acme/text-utils#^1"
      """

  Scenario: Removing a module keeps what something else still needs
    Given I ran "neoc add github:acme/http-client --yes"
    And I ran "neoc add github:acme/jobs"
    When I run "neoc remove http_client"
    Then it succeeds
    And the output says
      """
      Removed http_client 2.0.1
      """
    And the output does not mention "Removed simd_json"
    And neoc.lock has simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json
    And neoc.lock records the permission for simd_json as github:flying-dice/neoc-vnd-simd-json

  Scenario: Removing a module whose name is written in quotes removes its entry
    Given neoc.toml contains
      """
      [dependencies]
      "jobs" = "github:acme/jobs#^1"
      http_client = "github:acme/http-client#^2"
      """
    And I ran "neoc install"
    When I run "neoc remove jobs"
    Then it succeeds
    And neoc.toml is
      """
      [dependencies]
      http_client = "github:acme/http-client#^2"
      """

  Scenario: Removing a module that only something else brought in points at that module
    Given I ran "neoc add github:acme/http-client --yes"
    When I run "neoc remove simd_json"
    Then it fails saying "simd_json is not in neoc.toml; it is installed because http_client 2.0.1 needs it"
    And the fix is "remove http_client instead"

  Scenario: Removing something that is not there
    Given I ran "neoc add github:acme/http-client --yes"
    When I run "neoc remove toml"
    Then it fails saying "toml is not a dependency of this project"

  Scenario: Listing the project's modules
    Given I ran "neoc add github:acme/http-client --yes"
    When I run "neoc list"
    Then it succeeds
    And the output says
      """
      http_client 2.0.1  github:acme/http-client  luau
      simd_json 0.1.3  github:flying-dice/neoc-vnd-simd-json  native  allowed
      """

  Scenario: Listing the tree shows who needs what, and what is not allowed
    Given I ran "neoc add github:acme/http-client --yes"
    And neoc.toml contains
      """
      [dependencies]
      http_client = "github:acme/http-client#^2.0.1"
      jobs = "github:acme/jobs#^1"
      """
    When I run "neoc list --tree"
    Then it succeeds
    And the output says
      """
      http_client 2.0.1  github:acme/http-client  luau
        └─ simd_json 0.1.3  github:flying-dice/neoc-vnd-simd-json  native  not allowed
      jobs 1.0.0  github:acme/jobs  luau
        └─ simd_json 0.1.3  github:flying-dice/neoc-vnd-simd-json  native  not allowed
      """

  Scenario: A project with no dependencies lists none
    Given neoc.toml contains
      """
      main = "main.luau"
      """
    When I run "neoc list"
    Then it succeeds
    And the output says
      """
      No dependencies
      """

  Scenario: Asking why a module is there
    Given I ran "neoc add github:acme/http-client --yes"
    And I ran "neoc add github:acme/jobs"
    When I run "neoc why simd_json"
    Then it succeeds
    And the output says
      """
      simd_json 0.1.3 ← http_client 2.0.1 ← your project
      """

  Scenario: Asking why about a module that is not there
    Given I ran "neoc add github:acme/http-client --yes"
    When I run "neoc why toml"
    Then it fails saying "toml is not in this project's tree"
