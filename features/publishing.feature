Feature: Read a module's releases the way its author published them
  As a module author
  I want neoc to find my module's versions from my repository's release tags
  And to skip a broken release with a note rather than guess
  So that publishing is just tagging a release, and a mistake in one release does not break everyone

  Background:
    Given this machine is aarch64-apple-darwin running neoc 0.2.0

  Scenario: Tags that are not versions are not releases
    Given github:flying-dice/neoc-vnd-simd-json publishes
      | tag     | module    | kind | version |
      | nightly | simd_json | luau | 9.9.9   |
      | latest  | simd_json | luau | 9.9.8   |
      | vnext   | simd_json | luau | 9.9.7   |
      | v0.1.3  | simd_json | luau |         |
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json"
    Then it succeeds
    And neoc.lock has simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json

  Scenario: A monorepo can version its modules separately, with the module's name in the tag
    Given github:acme/formats publishes
      | tag         | module | kind |
      | json-v1.0.0 | json   | luau |
      | yaml-v2.0.0 | yaml   | luau |
      | yaml-v2.1.0 | yaml   | luau |
    When I run "neoc add github:acme/formats --module yaml"
    Then it succeeds
    And neoc.lock has yaml 2.1.0 from github:acme/formats

  Scenario: A module whose version disagrees with its release's tag is skipped, with a note
    Given github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind | version |
      | v0.1.3 | simd_json | luau |         |
      | v0.2.0 | simd_json | luau | 0.1.9   |
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json"
    Then it succeeds
    And the output mentions "note: skipped release v0.2.0: it says simd_json is 0.1.9, not 0.2.0"
    And neoc.lock has simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json

  Scenario: A release without its neoc-release.json is skipped, with a note
    Given github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind | index   |
      | v0.1.3 | simd_json | luau |         |
      | v0.2.0 | simd_json | luau | missing |
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json"
    Then it succeeds
    And the output mentions "note: skipped release v0.2.0: it has no neoc-release.json"
    And neoc.lock has simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json

  Scenario: The same version published by two releases is ambiguous, so neither is used
    Given github:acme/formats publishes
      | tag         | module | kind |
      | v1.0.0      | json   | luau |
      | json-v1.0.0 | json   | luau |
      | json-v0.9.0 | json   | luau |
    When I run "neoc add github:acme/formats"
    Then it succeeds
    And the output mentions "note: skipped json 1.0.0: it is published by more than one release (json-v1.0.0, v1.0.0)"
    And neoc.lock has json 0.9.0 from github:acme/formats

  Scenario: A tag naming a module its release does not contain is skipped
    Given github:acme/formats publishes
      | tag         | module | kind |
      | json-v1.1.0 | yaml   | luau |
      | json-v1.0.0 | json   | luau |
    When I run "neoc add github:acme/formats --module json"
    Then it succeeds
    And the output mentions "note: skipped release json-v1.1.0: its tag names json but it contains yaml"
    And neoc.lock has json 1.0.0 from github:acme/formats

  Scenario: A source whose every release is broken says why
    Given github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind | index   |
      | v0.1.3 | simd_json | luau | missing |
    And github:acme/app publishes
      | tag    | module | kind | depends on                                     |
      | v1.0.0 | app    | luau | simd_json=github:flying-dice/neoc-vnd-simd-json |
    When I run "neoc add github:acme/app"
    Then it fails saying "github:flying-dice/neoc-vnd-simd-json has no usable releases of simd_json (needed by app 1.0.0) skipped release v0.1.3: it has no neoc-release.json"
    And the fix is "publish a release with the neoc module release workflow"

  Scenario: A yanked version is not chosen for a new resolution
    Given github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind | yanked |
      | v0.1.3 | simd_json | luau |        |
      | v0.1.4 | simd_json | luau | yes    |
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json"
    Then it succeeds
    And neoc.lock has simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json

  Scenario: A yanked version that is already locked stays, even when the tree is resolved again
    Given github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind |
      | v0.1.3 | simd_json | luau |
      | v0.1.4 | simd_json | luau |
    And github:acme/text-utils publishes
      | tag    | module     | kind |
      | v1.0.0 | text_utils | luau |
    And I ran "neoc add github:flying-dice/neoc-vnd-simd-json"
    And release v0.1.4 of github:flying-dice/neoc-vnd-simd-json is yanked
    When I run "neoc add github:acme/text-utils"
    Then it succeeds
    And neoc.lock has simd_json 0.1.4 from github:flying-dice/neoc-vnd-simd-json

  Scenario: A version whose every match is yanked says so
    Given github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind | yanked |
      | v0.1.3 | simd_json | luau | yes    |
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json#^0.1"
    Then it fails saying "no version of simd_json matching ^0.1 can be used on this machine (needed by your project): 0.1.3 was yanked"

  Scenario: A deleted release that is already in the store keeps working
    Given github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   |
      | v0.1.3 | simd_json | native |
    And I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And I ran "neoc install"
    And release v0.1.3 of github:flying-dice/neoc-vnd-simd-json has been deleted
    When I run "neoc install"
    Then it succeeds
    And nothing was downloaded

  Scenario: A deleted release that is not in the store cannot be installed
    Given github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   |
      | v0.1.3 | simd_json | native |
    And I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And release v0.1.3 of github:flying-dice/neoc-vnd-simd-json has been deleted
    When I run "neoc install"
    Then it fails saying "github:flying-dice/neoc-vnd-simd-json no longer has release v0.1.3, and simd_json 0.1.3 is not in the store"
    And the fix is "restore the release, or run `neoc update simd_json` to choose another version"

  Scenario Outline: A release whose index gives a malformed version is skipped, with a note
    Given github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind | version   |
      | v0.1.3 | simd_json | luau |           |
      | v0.2.0 | simd_json | luau | <version> |
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json"
    Then it succeeds
    And the output mentions "note: skipped release v0.2.0: its neoc-release.json gives simd_json the version '<version>'"
    And the output mentions "<problem>"
    And neoc.lock has simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json

    Examples:
      | version  | problem                                   |
      | v0.2.0   | has a 'v' prefix                          |
      | 00.2.0   | is not a version                          |
      | 0.2.0-01 | the prerelease part '01' has a leading zero |
      | 1٢.0.0 | is not a version                       |
      | 99999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999999.0.0 | is larger than a version number can be |

  Scenario: A module whose every release is broken, in a source whose other modules are fine
    Given github:acme/formats publishes
      | tag         | module | kind | version |
      | yaml-v1.0.0 | yaml   | luau |         |
      | json-v1.0.0 | json   | luau | 0.9.0   |
    When I run "neoc add github:acme/formats --module json"
    Then it fails saying "github:acme/formats has no usable releases of json (needed by your project) skipped release json-v1.0.0: it says json is 0.9.0, not 1.0.0"

  Scenario: A note about a skipped release is shown when a run resolves again
    Given github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind |
      | v0.1.3 | simd_json | luau |
    And github:acme/text-utils publishes
      | tag    | module     | kind |
      | v1.0.0 | text_utils | luau |
    And I ran "neoc add github:flying-dice/neoc-vnd-simd-json"
    And github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind | index   |
      | v0.2.0 | simd_json | luau | missing |
    And neoc.toml contains
      """
      [dependencies]
      simd_json = "github:flying-dice/neoc-vnd-simd-json#^0.1.3"
      text_utils = "github:acme/text-utils#^1"
      """
    When I run "neoc install"
    Then it succeeds
    And the output says
      """
      Added text_utils 1.0.0 (luau)
      note: skipped release v0.2.0: it has no neoc-release.json
      """
