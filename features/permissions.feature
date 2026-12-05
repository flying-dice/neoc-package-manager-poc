Feature: Native code runs only when I allowed it, from the source I allowed it from
  As a developer
  I want native modules to load only with my permission, given for where they come from
  So that an edit to neoc.toml cannot quietly swap different native code in under a name I trusted

  Background:
    Given this machine is aarch64-apple-darwin running neoc 0.2.0
    And github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   |
      | v0.1.3 | simd_json | native |
    And github:someone-else/simd-json publishes
      | tag    | module    | kind   |
      | v0.1.3 | simd_json | native |

  Scenario: A native module added with neoc add loads
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    When the project's code requires "simd_json"
    Then it loads simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json

  Scenario: A native module in neoc.toml that was never allowed is refused
    Given neoc.toml contains
      """
      [dependencies]
      simd_json = "github:flying-dice/neoc-vnd-simd-json#^0.1"
      """
    When the project's code requires "simd_json"
    Then it fails saying "simd_json (github:flying-dice/neoc-vnd-simd-json) is native code and is not allowed"
    And the fix is "allow it with `neoc add github:flying-dice/neoc-vnd-simd-json`, or for one run with --allow simd_json"

  Scenario: --allow allows a native module for one run
    Given neoc.toml contains
      """
      [dependencies]
      simd_json = "github:flying-dice/neoc-vnd-simd-json#^0.1"
      """
    When the project's code requires "simd_json", allowing simd_json
    Then it loads simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json

  Scenario: A name in allow is not enough until the source it is for has been confirmed
    Given neoc.toml contains
      """
      allow = ["simd_json"]

      [dependencies]
      simd_json = "github:flying-dice/neoc-vnd-simd-json#^0.1"
      """
    When the project's code requires "simd_json"
    Then it fails saying "neoc.lock does not say which source its permission is for"
    And the fix is "confirm it with `neoc add github:flying-dice/neoc-vnd-simd-json`"

  Scenario: Confirming with neoc add records the source the permission is for
    Given neoc.toml contains
      """
      allow = ["simd_json"]

      [dependencies]
      simd_json = "github:flying-dice/neoc-vnd-simd-json#^0.1"
      """
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json" and answer "y"
    Then it succeeds
    And the output mentions "simd_json  github:flying-dice/neoc-vnd-simd-json  (needed by your project)"
    And neoc.lock records the permission for simd_json as github:flying-dice/neoc-vnd-simd-json

  Scenario: Pointing a name at a different source needs permission again
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And neoc.toml contains
      """
      allow = ["simd_json"]

      [dependencies]
      simd_json = "github:someone-else/simd-json#^0.1"
      """
    When the project's code requires "simd_json"
    Then it fails saying "simd_json is allowed from github:flying-dice/neoc-vnd-simd-json, but this simd_json comes from github:someone-else/simd-json"
    And the fix is "confirm the new source with `neoc add github:someone-else/simd-json`"

  Scenario: Luau modules need no permission
    Given github:acme/text-utils publishes
      | tag    | module     | kind |
      | v1.0.0 | text_utils | luau |
    And neoc.toml contains
      """
      [dependencies]
      text_utils = "github:acme/text-utils#^1"
      """
    When the project's code requires "text_utils"
    Then it loads text_utils 1.0.0 from github:acme/text-utils

  Scenario: One question covers every native module coming in, saying who needs each
    Given github:acme/fast-hash publishes
      | tag    | module    | kind   |
      | v1.0.0 | fast_hash | native |
    And github:acme/http-client publishes
      | tag    | module      | kind | depends on                                                                         |
      | v2.0.1 | http_client | luau | simd_json=github:flying-dice/neoc-vnd-simd-json#^0.1; fast_hash=github:acme/fast-hash#^1 |
    When I run "neoc add github:acme/http-client" and answer "y"
    Then it succeeds
    And the output says
      """
      This adds native code, which runs with your full permissions:
        fast_hash  github:acme/fast-hash  (needed by http_client 2.0.1)
        simd_json  github:flying-dice/neoc-vnd-simd-json  (needed by http_client 2.0.1)
      """
    And neoc.toml is
      """
      allow = ["fast_hash", "simd_json"]

      [dependencies]
      http_client = "github:acme/http-client#^2.0.1"
      """

  Scenario: Removing a module removes the permissions that came with it, and nothing else
    Given github:acme/http-client publishes
      | tag    | module      | kind | depends on                                           |
      | v2.0.1 | http_client | luau | simd_json=github:flying-dice/neoc-vnd-simd-json#^0.1 |
    And neoc.toml contains
      """
      allow = ["std:io"]
      """
    And I ran "neoc add github:acme/http-client --yes"
    When I run "neoc remove http_client"
    Then it succeeds
    And the output says
      """
      Removed http_client 2.0.1
      Removed simd_json 0.1.3 (nothing else needs it), and its permission
      """
    And neoc.toml is
      """
      allow = ["std:io"]
      """
    And neoc.lock records no permission for simd_json

  Scenario: A library on package.cpath is allowed by name, as without a project
    Given neoc.toml contains
      """
      allow = ["geo"]
      """
    And a native library "geo.dylib" built for neoc 0.2.0 is in "mods"
    And LUA_CPATH is set to "./mods/?.dylib"
    When the project's code requires "geo"
    Then it loads "mods/geo.dylib" through package.cpath

  Scenario: A library on package.cpath that is not allowed is refused
    Given a native library "geo.dylib" built for neoc 0.2.0 is in "mods"
    And LUA_CPATH is set to "./mods/?.dylib"
    When the project's code requires "geo"
    Then it fails saying "geo is a native library on package.cpath and is not allowed"
    And the fix is "--allow geo, or add it to allow in neoc.toml"
