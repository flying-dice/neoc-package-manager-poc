Feature: Only use native builds made for this neoc on this platform
  As a developer
  I want neoc to choose only builds that will load here, and to say why when there are none
  So that a module never fails halfway through a run because it was built for something else

  Background:
    Given this machine is aarch64-apple-darwin running neoc 0.2.0

  Scenario: A module with no build for this platform names the platforms it has
    Given github:acme/linux-only publishes
      | tag    | module     | kind   | platforms                |
      | v0.1.3 | linux_only | native | x86_64-unknown-linux-gnu |
    When I run "neoc add github:acme/linux-only --yes"
    Then it fails saying "no version of linux_only matching * can be used on this machine (needed by your project): 0.1.3: it has no build for aarch64-apple-darwin (it has: x86_64-unknown-linux-gnu)"
    And the fix is "ask its author to build it for aarch64-apple-darwin"

  Scenario: A module built only for another neoc says so
    Given github:acme/old-build publishes
      | tag    | module    | kind   | neoc  |
      | v0.1.3 | old_build | native | 0.1.0 |
    When I run "neoc add github:acme/old-build --yes"
    Then it fails saying "0.1.3: it was built for another neoc (its module ABI differs from this neoc's)"
    And the fix is "wait for a release built for neoc 0.2.0, or use the neoc it was built for"

  Scenario: The newest version that has a build here is chosen
    Given github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   | platforms                                      |
      | v0.1.3 | simd_json | native | aarch64-apple-darwin, x86_64-unknown-linux-gnu |
      | v0.1.4 | simd_json | native | x86_64-unknown-linux-gnu                       |
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    Then it succeeds
    And neoc.lock has simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json

  Scenario: A build for a neoc with the same module ABI is used
    Given neoc 0.2.1 builds native modules the same way as neoc 0.2.0
    And this machine is aarch64-apple-darwin running neoc 0.2.1
    And github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   | neoc  |
      | v0.1.3 | simd_json | native | 0.2.0 |
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    Then it succeeds
    And neoc.lock has simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json

  Scenario: One release can carry builds for several neoc versions
    Given this machine is aarch64-apple-darwin running neoc 0.3.0
    And github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   | neoc         |
      | v0.1.3 | simd_json | native | 0.2.0, 0.3.0 |
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    Then it succeeds
    And neoc.lock has builds of simd_json for aarch64-apple-darwin, x86_64-unknown-linux-gnu

  Scenario: A Luau module works on every platform and every neoc
    Given this machine is x86_64-unknown-linux-gnu running neoc 0.9.0
    And github:acme/text-utils publishes
      | tag    | module     | kind |
      | v1.0.0 | text_utils | luau |
    When I run "neoc add github:acme/text-utils"
    Then it succeeds
    And neoc.lock has builds of text_utils for any
