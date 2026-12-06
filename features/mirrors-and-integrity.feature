Feature: Fetch from a mirror and never run files that differ from what was locked
  As a developer behind a company proxy, or a team on a CDN
  I want a mirror to serve a source's files without changing which module it is
  And every download checked against neoc.lock
  So that a mirror can speed things up but can never change what runs

  Background:
    Given this machine is aarch64-apple-darwin running neoc 0.2.0
    And github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind   |
      | v0.1.3 | simd_json | native |

  Scenario: A mirror in neoc.toml serves a source, which stays the same source
    Given the mirror https://mirror.example.com/neoc/ has a copy of github:flying-dice/neoc-vnd-simd-json
    And neoc.toml contains
      """
      [mirrors]
      "github:flying-dice" = "https://mirror.example.com/neoc/"
      """
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    Then it succeeds
    And github:flying-dice/neoc-vnd-simd-json was read through https://mirror.example.com/neoc/
    And neoc.lock has simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json

  Scenario: Fetching through a mirror needs no new permission
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And the mirror https://mirror.example.com/neoc/ has a copy of github:flying-dice/neoc-vnd-simd-json
    And my user config has the mirror "github:flying-dice" = "https://mirror.example.com/neoc/"
    When the project's code requires "simd_json"
    Then it loads simd_json 0.1.3 from github:flying-dice/neoc-vnd-simd-json
    And simd_json 0.1.3 was downloaded through https://mirror.example.com/neoc/

  Scenario: The mirror with the longest matching prefix wins
    Given the mirror https://everything.example.com/ has a copy of github:flying-dice/neoc-vnd-simd-json
    And the mirror https://simd.example.com/ has a copy of github:flying-dice/neoc-vnd-simd-json
    And my user config has the mirror "github:flying-dice" = "https://everything.example.com/"
    And neoc.toml contains
      """
      [mirrors]
      "github:flying-dice/neoc-vnd-simd-json" = "https://simd.example.com/"
      """
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    Then it succeeds
    And github:flying-dice/neoc-vnd-simd-json was read through https://simd.example.com/

  Scenario: A prefix covers whole names only
    Given the mirror https://mirror.example.com/neoc/ has a copy of github:flying-dice/neoc-vnd-simd-json
    And my user config has the mirror "github:flying" = "https://mirror.example.com/neoc/"
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    Then it succeeds
    And github:flying-dice/neoc-vnd-simd-json was read through github.com

  Scenario: A mirror that lacks a source fails rather than quietly going around it
    Given the mirror https://mirror.example.com/neoc/ has no copy of github:flying-dice/neoc-vnd-simd-json
    And my user config has the mirror "github:flying-dice" = "https://mirror.example.com/neoc/"
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    Then it fails saying "the mirror https://mirror.example.com/neoc/ has no copy of github:flying-dice/neoc-vnd-simd-json"
    And the fix is "add it to the mirror, or remove the mirror for github:flying-dice"

  Scenario: A mirror that is not known at all is just as missing
    Given my user config has the mirror "github:flying-dice" = "https://nowhere.example.com/"
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    Then it fails saying "the mirror https://nowhere.example.com/ has no copy of github:flying-dice/neoc-vnd-simd-json"

  Scenario Outline: A mirror's credentials are never printed
    Given my user config has the mirror "<prefix>" = "<url>"
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    Then it fails saying "<error>"
    And nothing neoc printed shows "Secret-Marker-7"

    Examples:
      | prefix                                              | url                                          | error                                                  |
      | github:flying-dice                                  | https://me:Secret-Marker-7@nowhere.example.com/ | the mirror https://***@nowhere.example.com/ has no copy |
      | https://me:Secret-Marker-7@cdn.example.com/neoc/x/  | https://mirror.example.com/                  | mirror prefix 'https://***@cdn.example.com/neoc/x/' contains credentials |
      | https://me:Secret-Marker-7@cdn.example.com/neoc/x/  | http://mirror.example.com/                   | the mirror for 'https://***@cdn.example.com/neoc/x/' must be an https:// address |

  Scenario Outline: A mirror must be a https address for a remote source
    Given neoc.toml contains
      """
      [mirrors]
      "<prefix>" = "<url>"
      """
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    Then it fails saying "<error>"

    Examples:
      | prefix             | url                          | error                                                  |
      | github:flying-dice | http://mirror.example.com/   | the mirror for 'github:flying-dice' must be an https:// address |
      | file:../vendor     | https://mirror.example.com/  | file: sources are local and cannot be mirrored          |
      | flying-dice        | https://mirror.example.com/  | mirror prefix 'flying-dice' is a bare name |

  Scenario Outline: Files altered by a mirror are caught before anything is installed
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And the mirror <mirror> has a copy of github:flying-dice/neoc-vnd-simd-json with altered files
    And my user config has the mirror "github:flying-dice" = "<mirror>"
    When the project's code requires "simd_json"
    Then it fails saying "the aarch64-apple-darwin build of simd_json 0.1.3 from <shown> does not match neoc.lock"
    And the fix is "nothing was installed; check the mirror or the network, then try again"
    And nothing neoc printed shows "Secret-Marker-7"

    Examples:
      | mirror                                              | shown                                    |
      | https://mirror.example.com/neoc/                    | https://mirror.example.com/neoc/         |
      | https://me:Secret-Marker-7@mirror.example.com/neoc/ | https://***@mirror.example.com/neoc/     |

  Scenario: A release whose files were replaced after locking is refused
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And release v0.1.3 of github:flying-dice/neoc-vnd-simd-json has had its files replaced
    When I run "neoc install"
    Then it fails saying "simd_json 0.1.3's files in release v0.1.3 of github:flying-dice/neoc-vnd-simd-json were replaced after neoc.lock was written"
    And the fix is "if the new files are expected, run `neoc update simd_json`"

  Scenario: Accepting replaced files with neoc update
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And release v0.1.3 of github:flying-dice/neoc-vnd-simd-json has had its files replaced
    And I ran "neoc update simd_json"
    When I run "neoc install"
    Then it succeeds

  Scenario Outline: Changing another dependency never re-trusts a release that changed after locking
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And github:acme/text-utils publishes
      | tag    | module     | kind |
      | v1.0.0 | text_utils | luau |
    And <change>
    When I run "neoc add github:acme/text-utils"
    Then it fails saying "<problem>"
    And the fix is "run `neoc update simd_json`"
    And neoc.lock is unchanged
    And neoc.toml is unchanged

    Examples:
      | change                                                                          | problem                                                                                                      |
      | release v0.1.3 of github:flying-dice/neoc-vnd-simd-json has had its files replaced | simd_json 0.1.3's files in release v0.1.3 of github:flying-dice/neoc-vnd-simd-json were replaced after neoc.lock was written |
      | release v0.1.3 of github:flying-dice/neoc-vnd-simd-json has moved to commit d00d1e | release v0.1.3 of github:flying-dice/neoc-vnd-simd-json now points at commit d00d1e, not c0ffee0 as neoc.lock records |

  Scenario: Fetching a locked build checks that its release still points at the locked commit
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And release v0.1.3 of github:flying-dice/neoc-vnd-simd-json has moved to commit d00d1e
    When I run "neoc install --locked"
    Then it fails saying "release v0.1.3 of github:flying-dice/neoc-vnd-simd-json now points at commit d00d1e, not c0ffee0 as neoc.lock records"
    And the fix is "if the move is expected, run `neoc update simd_json`; otherwise ask the publisher why the tag moved"

  Scenario: Accepting a moved release with neoc update
    Given I ran "neoc add github:flying-dice/neoc-vnd-simd-json --yes"
    And release v0.1.3 of github:flying-dice/neoc-vnd-simd-json has moved to commit d00d1e
    When I run "neoc update simd_json"
    Then it succeeds
    And neoc.lock records simd_json at commit d00d1e

  Scenario: An https folder can be mirrored too
    Given the https folder https://cdn.example.com/neoc/fast_hash/1.2.0/ holds
      | module    | kind | version |
      | fast_hash | luau | 1.2.0   |
    And the mirror https://mirror.example.com/cdn/ has a copy of https://cdn.example.com/neoc/fast_hash/1.2.0/
    And my user config has the mirror "https://cdn.example.com/neoc/" = "https://mirror.example.com/cdn/"
    When I run "neoc add https://cdn.example.com/neoc/fast_hash/1.2.0/"
    Then it succeeds
    And https://cdn.example.com/neoc/fast_hash/1.2.0/ was read through https://mirror.example.com/cdn/
