Feature: Get exactly the same modules on every machine, every time
  As a developer on a team
  I want neoc.lock to fix every version, checksum and platform build
  So that my teammates, CI and production run exactly what I tested

  Background:
    Given this machine is aarch64-apple-darwin running neoc 0.2.0
    And github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   | platforms                                      |
      | v0.1.3 | simd_json | native | aarch64-apple-darwin, x86_64-unknown-linux-gnu |
    And github:acme/http-client publishes
      | tag    | module      | kind | depends on                                           |
      | v2.0.1 | http_client | luau | simd_json=github:flying-dice/neoc-vnd-simd-json#^0.1 |

  Scenario: A newer release does not change what is locked
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   |
      | v0.1.4 | simd_json | native |
    When I run "neoc install"
    Then it succeeds
    And neoc.lock is unchanged
    And neoc.lock has simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json

  Scenario: The first run on a fresh machine fetches what is missing
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    When the project's code requires "simd_json"
    Then it loads simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json
    And the output says
      """
      Fetched simd_json 0.1.3
      """

  Scenario: Once fetched, a run reads nothing from the network
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And I ran "neoc install"
    When the project's code requires "simd_json"
    Then it loads simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json
    And nothing was read from the network

  Scenario: Two projects using the same build share one copy of it
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And I ran "neoc install"
    And I am in the folder "../other-project"
    And I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    When I run "neoc install"
    Then it succeeds
    And nothing was downloaded

  Scenario: Editing neoc.toml is picked up by the next run, keeping what was locked
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   |
      | v0.1.4 | simd_json | native |
    And neoc.toml contains
      """
      allow = ["simd_json"]

      [dependencies]
      simd_json = "github:flying-dice/neoc-vnd-simd-json#^0.1.3"
      http_client = "github:acme/http-client#^2"
      """
    When the project's code requires "http_client"
    Then it loads http_client 2.0.1 from github:acme/http-client
    And the output says
      """
      Added http_client 2.0.1 (luau)
      """
    And neoc.lock has simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json

  Scenario: --locked refuses to change an out-of-date neoc.lock
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And neoc.toml contains
      """
      allow = ["simd_json"]

      [dependencies]
      simd_json = "github:flying-dice/neoc-vnd-simd-json#^0.1.3"
      http_client = "github:acme/http-client#^2"
      """
    When I run "neoc install --locked"
    Then it fails saying "neoc.lock is out of date: neoc.toml's dependencies changed since neoc.lock was written"
    And the fix is "run neoc install without --locked, and commit the new neoc.lock"
    And neoc.lock is unchanged

  Scenario: --locked without a neoc.lock fails
    Given neoc.toml contains
      """
      [dependencies]
      http_client = "github:acme/http-client#^2"
      """
    When I run "neoc install --locked"
    Then it fails saying "there is no neoc.lock, and --locked forbids writing one"

  Scenario: --locked with nothing to lock is fine
    Given neoc.toml contains
      """
      main = "main.luau"
      """
    When I run "neoc install --locked"
    Then it succeeds
    And the output mentions "0 module(s) ready"

  Scenario: A require with --locked and an up-to-date neoc.lock works
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    When I run "neoc require simd_json --locked"
    Then it loads simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json

  Scenario: neoc.lock holds every platform's build, so it works on any of them
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    Then it succeeds
    And neoc.lock has builds of simd_json for aarch64-apple-darwin, x86_64-unknown-linux-gnu

  Scenario: A neoc.lock written on a Mac installs on Linux without resolving again
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And this machine is x86_64-unknown-linux-gnu running neoc 0.2.0
    When I run "neoc install --locked"
    Then it succeeds
    And simd_json 0.1.3 was downloaded through github.com
    And neoc.lock is unchanged

  Scenario: A platform the module was never built for fails with the platforms it has
    Given github:acme/mac-only publishes
      | tag    | module   | kind   | platforms            |
      | v1.0.0 | mac_only | native | aarch64-apple-darwin |
    And I ran "neoc add github:acme/mac-only --yes"
    And this machine is x86_64-unknown-linux-gnu running neoc 0.2.0
    When I run "neoc install"
    Then it fails saying "mac_only 1.0.0 (github:acme/mac-only) has no build for x86_64-unknown-linux-gnu in neoc.lock (it has: aarch64-apple-darwin)"
    And the fix is "ask its author to build it for x86_64-unknown-linux-gnu, or run this project on one of those platforms"

  Scenario: A new neoc whose native modules differ resolves again, to builds made for it
    Given github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   | neoc         |
      | v0.1.4 | simd_json | native | 0.2.0, 0.3.0 |
    And I ran "neoc add github:flying-dice/neoc-vnd-simd-json#=0.1.3 --yes"
    And neoc.toml contains
      """
      allow = ["simd_json"]

      [dependencies]
      simd_json = "github:flying-dice/neoc-vnd-simd-json#^0.1.3"
      """
    And I ran "neoc install"
    And this machine is aarch64-apple-darwin running neoc 0.3.0
    When I run "neoc install"
    Then it succeeds
    And the output says
      """
      Updated simd_json 0.1.3 → 0.1.4
      """

  Scenario: --locked refuses a neoc.lock made for a neoc whose native modules differ
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And this machine is aarch64-apple-darwin running neoc 0.3.0
    When I run "neoc install --locked"
    Then it fails saying "neoc.lock was written for neoc 0.2.0, whose native modules differ from this neoc's (0.3.0)"

  Scenario: A new neoc whose native modules are unchanged keeps neoc.lock as it is
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And neoc 0.2.1 builds native modules the same way as neoc 0.2.0
    And this machine is aarch64-apple-darwin running neoc 0.2.1
    When I run "neoc install --locked"
    Then it succeeds
    And neoc.lock is unchanged

  Scenario: A damaged neoc.lock says how to recover
    Given neoc.toml contains
      """
      [dependencies]
      http_client = "github:acme/http-client#^2"
      """
    And the file "neoc.lock" exists
    When I run "neoc install"
    Then it fails saying "neoc.lock is damaged"
    And the fix is "delete it and run neoc install to write it again"

  Scenario: A neoc.lock from a newer neoc is not guessed at
    Given neoc.toml contains
      """
      [dependencies]
      http_client = "github:acme/http-client#^2"
      """
    And the file "neoc.lock" contains
      """
      version = 2
      """
    When I run "neoc install"
    Then it fails saying "neoc.lock is format 2, which this neoc does not read"
    And the fix is "upgrade neoc, or delete it and run neoc install"

  Scenario: A neoc.lock that names a module it does not list is damaged
    Given neoc.toml contains
      """
      [dependencies]
      http_client = "github:acme/http-client#^2"
      """
    And the file "neoc.lock" contains
      """
      version = 1
      neoc = "0.2.0"
      abi = "neoc-module/1 luau/0.705 mlua/0.12.2+neoc0.2.0"

      [dependencies]
      http_client = "github:acme/http-client#^2"

      [resolved]
      http_client = "http_client 2.0.1 github:acme/http-client"
      """
    When I run "neoc install"
    Then it fails saying "neoc.lock is damaged: (project) needs http_client as 'http_client 2.0.1 github:acme/http-client', which it does not list"

  Scenario Outline: A neoc.lock that lost part of itself is damaged, not an empty tree
    Given I ran "neoc add github:acme/http-client --yes"
    And <damage>
    When I run "neoc install --locked"
    Then it fails saying "neoc.lock is damaged: <problem>"
    And the fix is "delete it and run neoc install"

    Examples:
      | damage                                                                                         | problem                                                           |
      | neoc.lock ends just before "[resolved]"                                                        | it has no resolved                                                |
      | neoc.lock ends just after "[[package]]"                                                        | package number 1 has no key                                       |
      | someone edited "neoc.lock", replacing "http_client = "http_client" with "other = "http_client" | it does not say which package http_client is                       |
      | someone edited "neoc.lock", replacing "version = "2.0.1"" with "version = 201"               | package 'http_client 2.0.1 github:acme/http-client' has a version that is not a string |
      | someone edited "neoc.lock", replacing "target = "any"" with "target = 1"                       | package 'http_client 2.0.1 github:acme/http-client' has a build that has a target that is not a string |
      | someone edited "neoc.lock", replacing "http_client = "http_client" with "http_client = 5 #"     | it resolves http_client to 5, which is not a package                |
      | someone edited "neoc.lock", replacing "http_client = "github:" with "http_client = 5 #"         | it asks for http_client as 5, which is not a source                 |
      | someone edited "neoc.lock", replacing "simd_json = "github:" with "simd_json = 3 #""             | it gives simd_json's permission to 3, which is not a source         |
      | someone edited "neoc.lock", replacing "key = "http_client 2.0.1" with "key = "x" #"               | package 'x' has a key that is not a name, a version and a source    |
      | someone edited "neoc.lock", replacing "{ simd_json = "simd_json" with "{ simd_json = 3, x = "simd_json" | package 'http_client 2.0.1 github:acme/http-client' needs simd_json as 3, which is not a package |

  Scenario: A command that needs a project says how to start one
    When I run "neoc install"
    Then it fails saying "there is no neoc.toml here or in any folder above"
    And the fix is "neoc add <source> creates one"

  Scenario: A fetch that was interrupted leaves nothing half-installed behind
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And an earlier fetch was interrupted, leaving half-written modules in the store
    When the project's code requires "simd_json"
    Then it loads simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json
    And the output says
      """
      Fetched simd_json 0.1.3
      """

  Scenario: Several installs at once into one empty store all succeed and share one copy of each build
    Given github:acme/kit publishes
      | tag    | module | kind | files                                                  |
      | v1.0.0 | a      | luau | init.luau, a1.luau, a2.luau, a3.luau, a4.luau, a5.luau |
      | v1.0.0 | b      | luau | init.luau, b1.luau, b2.luau, b3.luau, b4.luau, b5.luau |
      | v1.0.0 | c      | luau | init.luau, c1.luau, c2.luau, c3.luau, c4.luau, c5.luau |
      | v1.0.0 | d      | luau | init.luau, d1.luau, d2.luau, d3.luau, d4.luau, d5.luau |
      | v1.0.0 | e      | luau | init.luau, e1.luau, e2.luau, e3.luau, e4.luau, e5.luau |
      | v1.0.0 | f      | luau | init.luau, f1.luau, f2.luau, f3.luau, f4.luau, f5.luau |
    And neoc.toml contains
      """
      [dependencies]
      a = "github:acme/kit#^1"
      b = "github:acme/kit#^1"
      c = "github:acme/kit#^1"
      d = "github:acme/kit#^1"
      e = "github:acme/kit#^1"
      f = "github:acme/kit#^1"
      """
    And I ran "neoc install"
    When 8 runs of "neoc install --locked" start at once, 3 times over, each time from an empty store
    Then every run succeeds
    And the store holds nothing half-written
    And running "neoc install --locked" again downloads nothing
