Feature: Say where a module comes from with a full source
  As a developer
  I want every dependency to be a full source, one place with one spelling
  So that there is never a doubt which module I mean, and nothing can be swapped in by a similar name

  Background:
    Given this machine is aarch64-apple-darwin running neoc 0.2.0
    And github:flying-dice/neoc-vnd-simd-json publishes
      | tag    | module    | kind |
      | v0.1.3 | simd_json | luau |

  Scenario Outline: A source that is not a full source is refused before anything is fetched, with the fix
    When I run "neoc add '<source>'"
    Then it fails saying "<error>"
    And the fix is "<fix>"
    And nothing was read from the network

    Examples: shorthand and other package managers' forms
      | source                                    | error                                                   | fix                                                        |
      | simd_json                                 | is a bare name; neoc has no catalogue yet               | use github:owner/repo (or gitlab:, https:, file:)          |
      | flying-dice/neoc-vnd-simd-json            | has no source type                                      | write github:flying-dice/neoc-vnd-simd-json                |
      | ./mods/simd_json                          | is a path without file:                                 | write file:./mods/simd_json                                |
      | cdn.example.com/neoc/x/                   | has no scheme                                           | write https://cdn.example.com/neoc/x/                      |
      | npm:left-pad                              | unknown source type 'npm:'                              | use one of: github:owner/repo                              |
      | github://flying-dice/neoc-vnd-simd-json   | has '//' after github:                                  | write github:flying-dice/neoc-vnd-simd-json                |
      | git+https://github.com/acme/x             | is a git source; modules are installed from releases    | use github:owner/repo or gitlab:group/project              |
      | git@github.com:acme/x.git                 | is a git source                                         | use github:owner/repo                                      |

    Examples: ranges
      | source                                    | error                                                   | fix                                                        |
      | github:acme/x#v1.2.0                      | 'v1.2.0' is a tag, but the part after '#' is a version range | write #=1.2.0 for exactly that version                |
      | github:acme/x#main                        | looks like a branch or ref                              | use a range such as #^1.2                                  |
      | github:acme/x#                            | ends in '#' with no version range                       | remove the '#', or add a range such as #^1.2               |
      | github:acme/x#^1 \|\| ^2                  | '\|\|' (npm syntax) is not supported                    | use one range, such as ^1.2                                |
      | github:acme/x#1.2 - 1.4                   | hyphen ranges (npm syntax) are not supported            | write >=1.2, <1.5                                          |
      | github:acme/x#sha256=0000                 | a #sha256= pin is for https: folders                    | remove the #sha256= part                                   |

    Examples: https and file
      | source                                                                | error                                                     | fix                                   |
      | http://cdn.example.com/neoc/x/                                        | uses http://; native code is only fetched over https       | use https://                          |
      | https://me:secret@cdn.example.com/neoc/x/                             | contains credentials                                       | set NEOC_TOKEN_<HOST>                 |
      | https://cdn.example.com/neoc/x/1.0.0/neoc-x-1.0.0-neoc0.2.0-aarch64-apple-darwin.tar.gz | points at one file, which is one platform's build | use https://cdn.example.com/neoc/x/1.0.0/ |
      | https://cdn.example.com/neoc/x/1.0.0/#^1.0                            | an https: folder is one fixed version                      | put the version in the folder's address |
      | file://../my-mod                                                      | 'file://' must be followed by an absolute path             | write file:../my-mod                  |
      | file:~/my-mod                                                         | '~' is not expanded                                        | use a path relative to the project    |
      | gitlab:platform/neoc/-/releases                                       | contains '/-/'                                             | gitlab:platform/neoc                  |
      | https://github.com/acme/x#sha256=0000000000000000000000000000000000000000000000000000000000000000 | 'https://github.com/acme/x#sha256=0000000000000000000000000000000000000000000000000000000000000000': a #sha256= pin is for https: folders | remove the #sha256= part |
      | https://gitlab.com/acme/x#sha256=0000000000000000000000000000000000000000000000000000000000000000 | a #sha256= pin is for https: folders | remove the #sha256= part |

  Scenario Outline: A source carrying credentials is refused without printing them
    When I run "neoc add '<source>'"
    Then it fails saying "<error>"
    And nothing neoc printed shows "Secret-Marker-7"

    Examples:
      | source                                                     | error                                  |
      | https://me:Secret-Marker-7@cdn.example.com/neoc/x/         | 'https://***@cdn.example.com/neoc/x/' contains credentials |
      | https://Secret-Marker-7@cdn.example.com/neoc/x/            | contains credentials                   |
      | github+https://Secret-Marker-7@github.example.com/acme/x   | contains credentials                   |
      | git+https://me:Secret-Marker-7@github.com/acme/x           | is a git source                        |
      | me:Secret-Marker-7@cdn.example.com/neoc/x/                 | '***@cdn.example.com/neoc/x/' has no source type |
      | https://cdn.example.com/neoc/x/?token=Secret-Marker-7      | 'https://cdn.example.com/neoc/x/?***' has a query string |
      | https://me:p@Secret-Marker-7@cdn.example.com/neoc/x/       | contains credentials                   |
      | https://me:pa/Secret-Marker-7@cdn.example.com/neoc/x/      | 'https://***@cdn.example.com/neoc/x/'  |
      | Secret-Marker-7@cdn.example.com/neoc/x/                    | has no source type                     |
      | https://me:pa Secret-Marker-7@cdn.example.com/neoc/x/      | contains credentials                   |
      | Secret-Marker-7@cdn.example.com                            | has no source type                     |
      | me:Secret-Marker-7@cdn.example.com:8080                    | unknown source type                    |
      | https://cdn.example.com/neoc/x-?token=Secret-Marker-7      | has a query string                     |
      | github:acme/x#Secret-Marker-7@y                            | 'github:***@y'                         |
      | github:acme/x#^1.0?token=Secret-Marker-7                   | '^1.0?***' is not a version comparator |
      | https:///me:Secret-Marker-7@cdn.example.com/neoc/x/        | 'https://***@cdn.example.com/neoc/x/' contains credentials |
      | https://\/me:Secret-Marker-7@cdn.example.com/neoc/x/      | 'https://***@cdn.example.com/neoc/x/' contains credentials |
      | Secret-Marker-7:x@github.com/acme/x                        | '***@github.com/acme/x' has no source type |
      | github:Secret-Marker-7:x@acme/x                            | 'github:***@acme/x'                    |
      | Secret-Marker-7://x@cdn.example.com/neoc/x/                | '***@cdn.example.com/neoc/x/' has no source type |
      | https://me:Secret-Marker-7?x@cdn.example.com/neoc/x/         | 'https://***' has no valid host        |
      | https://cdn.example.com/neoc/x/?sig=Secret-Marker-7@x      | 'https://***' has no valid host        |
      | me:Secret-Marker-7@cdn.example.com/x?r=https://y.example.com | '***@cdn.example.com/x?***' has no source type |
      | https://me:Secret-Marker-7#x@cdn.example.com/neoc/x/#^1      | 'https://***@cdn.example.com/neoc/x/#^1' contains credentials |

  Scenario: A source mixing both kinds of quote is refused without printing its credentials
    When I run "neoc add https://me:Secret-Marker-7\'x@cdn.example.com/neoc/x\"y/"
    Then it fails saying "contains credentials"
    And nothing neoc printed shows "Secret-Marker-7"

  Scenario Outline: A source typed where a module name belongs is never printed with its credentials
    Given neoc.toml holds main = "x.luau"
    When I run "<command> https://me:Secret-Marker-7@cdn.example.com/neoc/x/"
    Then it fails saying "https://***@cdn.example.com/neoc/x/"
    And nothing neoc printed shows "Secret-Marker-7"

    Examples:
      | command      |
      | neoc remove  |
      | neoc why     |
      | neoc require |

  Scenario Outline: A source in any form, anywhere on the command line, is never printed with its credentials
    Given neoc.toml holds main = "x.luau"
    When I run "<command>"
    Then it fails saying "<shown>"
    And nothing neoc printed shows "Secret-Marker-7"

    Examples:
      | command                                                                   | shown                                 |
      | neoc why me:Secret-Marker-7@cdn.example.com/neoc/x/                       | ***@cdn.example.com/neoc/x/ is not in |
      | neoc remove Secret-Marker-7:x@cdn.example.com                             | ***@cdn.example.com is not a dependency |
      | neoc why cdn.example.com/neoc/x?token=Secret-Marker-7                     | cdn.example.com/neoc/x?*** is not in  |
      | neoc require foo --from=https://me:Secret-Marker-7@cdn.example.com/neoc/x/ | https://***@cdn.example.com/neoc/x/  |
      | neoc require foo --fr=https://me:Secret-Marker-7@cdn.example.com/neoc/x/  | https://***@cdn.example.com/neoc/x/   |
      | neoc require foo --app=https://me:Secret-Marker-7@cdn.example.com/neoc/x/ | https://***@cdn.example.com/neoc/x/   |

  Scenario: A dependency named by a source in neoc.toml is refused without printing its credentials
    Given neoc.toml contains
      """
      [dependencies]
      "https://me:Secret-Marker-7@cdn.example.com/neoc/x/" = "foo"
      """
    When I run "neoc install"
    Then it fails saying "'https://***@cdn.example.com/neoc/x/' cannot be a dependency's name"
    And nothing neoc printed shows "Secret-Marker-7"

  Scenario: A neoc.lock edited to hold a source with credentials is refused without printing them
    Given github:acme/tools publishes
      | tag    | module | kind |
      | v1.0.0 | tools  | luau |
    And I ran "neoc add github:acme/tools"
    And someone edited "neoc.lock", replacing "github:acme/tools" with "https://me:Secret-Marker-7@cdn.example.com/neoc/x/"
    When I run "neoc list"
    Then it fails saying "neoc.lock is damaged"
    And nothing neoc printed shows "Secret-Marker-7"

  Scenario: An https folder with an "@" in its path is a source like any other
    Given the https folder https://cdn.example.com/@neoc/tools/ holds
      | module | kind | version |
      | tools  | luau | 1.0.0   |
    And I ran "neoc add https://cdn.example.com/@neoc/tools/"
    When I run "neoc list"
    Then it succeeds
    And the output mentions "https://cdn.example.com/@neoc/tools/"

  Scenario Outline: An https folder with an "@" in its path is refused for what is wrong with it, shown as typed
    When I run "neoc add <source>"
    Then it fails saying "<error>"

    Examples:
      | source                                   | error                                                       |
      | https://cdn.example.com/@neoc/tools/#^2  | 'https://cdn.example.com/@neoc/tools/#^2': an https: folder is one fixed version |
      | https://cdn.example.com/@neoc/missing/   | https://cdn.example.com/@neoc/missing/                      |

  Scenario: A mistyped command line never prints the credentials in it
    When I run "neoc add github:acme/x https://me:Secret-Marker-7@cdn.example.com/neoc/x/"
    Then it fails saying "unrecognized arguments: https://***@cdn.example.com/neoc/x/"
    And nothing neoc printed shows "Secret-Marker-7"

  Scenario Outline: A source that is malformed is refused
    When I run "neoc add '<source>'"
    Then it fails saying "<error>"

    Examples:
      | source                                | error                                                             |
      |                                       | an empty dependency source                                        |
      | github:acme                           | expected owner/repo after github:, got 1 segment(s)               |
      | github:acme/x/simd_json               | got 3 segment(s); a release's modules are chosen by the dependency's name, not by a path |
      | github:acme/x?ref=main                | not a valid github path segment                                   |
      | gitlab:acme                           | expected group/project after gitlab:                              |
      | https://cdn.example.com/              | points at a site's root                                           |
      | https://cdn.example.com/neoc/?v=1     | has a query string                                                |
      | https://cdn.example.com:http/neoc/x/  | has a port that is not a number from 1 to 65535                   |
      | https://cdn.example.com:99999/neoc/x/ | has a port that is not a number from 1 to 65535                   |
      | github+https://github.com:x/acme/x    | has a port that is not a number from 1 to 65535                   |
      | https://github.com:0/acme/x           | has a port that is not a number from 1 to 65535                   |
      | https://[::1/neoc/x/                  | has a host neoc cannot read                                       |
      | https://exa℀mple.com/neoc/x/          | has a host neoc cannot read                                       |
      | https://cdn.example.com/a/../b/       | contains '.' or '..' in its path                                  |
      | file://fileserver/share/my-mod        | file:// names host 'fileserver'; only local paths are supported   |
      | file:mods\\my-mod                     | uses backslashes                                                  |
      | file:                                 | has no path                                                       |
      | github:acme/x#=1.2.3.4                | is not a version comparator                                       |
      | github:acme//x                        | has an empty path segment                                         |
      | github:-acme/x                        | '-acme' is not a GitHub user or organisation name                 |
      | @scope/pkg                            | has no source type                                                |
      | github:acme/my repo                   | contains a space                                                  |
      | https:///neoc/x/                      | has no valid host                                                 |
      | https://cdn.example.com/x/#sha256=abc | #sha256= needs 64 hexadecimal characters                          |
      | file:../my-mod#v1                     | a file: source takes no '#…' part                                 |

  Scenario Outline: Every spelling of one repository is the same source
    When I run "neoc add '<spelling>'"
    Then it succeeds
    And neoc.toml is
      """
      [dependencies]
      simd_json = "github:flying-dice/neoc-vnd-simd-json#^0.1.3"
      """

    Examples:
      | spelling                                                   |
      | github:flying-dice/neoc-vnd-simd-json                      |
      | GitHub:Flying-Dice/Neoc-Vnd-Simd-Json                      |
      | github:flying-dice/neoc-vnd-simd-json.git                  |
      | https://github.com/flying-dice/neoc-vnd-simd-json          |
      | https://github.com/flying-dice/neoc-vnd-simd-json.git/     |
      | github+https://github.com/flying-dice/neoc-vnd-simd-json   |
      | github+https://github.com:443/flying-dice/neoc-vnd-simd-json |
      | github:flying-dice/neoc-vnd-simd-json/                     |

  Scenario: A GitLab project in nested groups
    Given gitlab:platform/neoc/fast-hash publishes
      | tag    | module    | kind |
      | v1.2.4 | fast_hash | luau |
    When I run "neoc add https://gitlab.com/platform/neoc/fast-hash"
    Then it succeeds
    And neoc.toml is
      """
      [dependencies]
      fast_hash = "gitlab:platform/neoc/fast-hash#^1.2.4"
      """

  Scenario: A self-hosted GitLab names its host
    Given gitlab+https://gitlab.example.com/platform/neoc/fast-hash publishes
      | tag    | module    | kind |
      | v1.2.4 | fast_hash | luau |
    When I run "neoc add gitlab+https://gitlab.example.com/platform/neoc/fast-hash#^1.2"
    Then it succeeds
    And neoc.lock has fast_hash 1.2.4 from gitlab+https://gitlab.example.com/platform/neoc/fast-hash

  Scenario: GitHub Enterprise names its host
    Given github+https://github.example.com/acme/fast-hash publishes
      | tag    | module    | kind |
      | v1.2.4 | fast_hash | luau |
    When I run "neoc add github+https://GitHub.Example.com/acme/fast-hash"
    Then it succeeds
    And neoc.toml is
      """
      [dependencies]
      fast_hash = "github+https://github.example.com/acme/fast-hash#^1.2.4"
      """

  Scenario Outline: A forge on another port is another server, never the public one
    Given <source> publishes
      | tag    | module    | kind |
      | v1.2.4 | fast_hash | luau |
    When I run "neoc add <source>"
    Then it succeeds
    And neoc.toml is
      """
      [dependencies]
      fast_hash = "<source>#^1.2.4"
      """

    Examples:
      | source                                                |
      | github+https://github.com:8443/acme/fast-hash          |
      | gitlab+https://gitlab.com:8443/platform/neoc/fast-hash |

  Scenario: An https folder is one fixed version, with no range to write
    Given the https folder https://cdn.example.com/neoc/fast_hash/1.2.0/ holds
      | module    | kind   | version |
      | fast_hash | native | 1.2.0   |
    When I run "neoc add https://cdn.example.com/neoc/fast_hash/1.2.0 --yes"
    Then it succeeds
    And neoc.toml is
      """
      allow = ["fast_hash"]

      [dependencies]
      fast_hash = "https://cdn.example.com/neoc/fast_hash/1.2.0/"
      """
    And neoc.lock has fast_hash 1.2.0 from https://cdn.example.com/neoc/fast_hash/1.2.0/

  Scenario: Pasting the folder's neoc-release.json means the folder
    Given the https folder https://cdn.example.com/neoc/fast_hash/1.2.0/ holds
      | module    | kind | version |
      | fast_hash | luau | 1.2.0   |
    When I run "neoc add https://cdn.example.com/neoc/fast_hash/1.2.0/neoc-release.json"
    Then it succeeds
    And neoc.toml is
      """
      [dependencies]
      fast_hash = "https://cdn.example.com/neoc/fast_hash/1.2.0/"
      """

  Scenario: An https folder pinned by #sha256= is refused when it changed
    Given the https folder https://cdn.example.com/neoc/fast_hash/1.2.0/ holds
      | module    | kind | version |
      | fast_hash | luau | 1.2.0   |
    When I run "neoc add https://cdn.example.com/neoc/fast_hash/1.2.0/#sha256=0000000000000000000000000000000000000000000000000000000000000000"
    Then it fails saying "is not the release pinned by #sha256= (its neoc-release.json changed)"
    And there is no neoc.toml

  Scenario Outline: Every module that pins an https folder has its pin checked, whichever is resolved first
    Given the https folder https://cdn.example.com/neoc/fast_hash/1.2.0/ holds
      | module    | kind | version |
      | fast_hash | luau | 1.2.0   |
    And github:acme/loose publishes
      | tag    | module | kind | depends on                                              |
      | v1.0.0 | loose  | luau | fast_hash=https://cdn.example.com/neoc/fast_hash/1.2.0/ |
    And github:acme/strict publishes
      | tag    | module | kind | depends on                                                                                     |
      | v1.0.0 | strict | luau | fast_hash=https://cdn.example.com/neoc/fast_hash/1.2.0/#sha256=0000000000000000000000000000000000000000000000000000000000000000 |
    And neoc.toml contains
      """
      [dependencies]
      <first> = "github:acme/<first>#^1"
      <second> = "github:acme/<second>#^1"
      """
    When I run "neoc install"
    Then it fails saying "https://cdn.example.com/neoc/fast_hash/1.2.0/ is not the release pinned by #sha256= (its neoc-release.json changed)"

    Examples:
      | first  | second |
      | loose  | strict |
      | strict | loose  |

  Scenario: Adding a pin to an https folder that is already a dependency checks the pin
    Given the https folder https://cdn.example.com/neoc/fast_hash/1.2.0/ holds
      | module    | kind | version |
      | fast_hash | luau | 1.2.0   |
    And I ran "neoc add https://cdn.example.com/neoc/fast_hash/1.2.0/"
    When I run "neoc add https://cdn.example.com/neoc/fast_hash/1.2.0/#sha256=0000000000000000000000000000000000000000000000000000000000000000"
    Then it fails saying "is not the release pinned by #sha256= (its neoc-release.json changed)"
    And neoc.toml is unchanged

  Scenario: An https address with no neoc release there
    Given the https folder https://cdn.example.com/neoc/fast_hash/1.2.0/ holds
      | module    | kind | version |
      | fast_hash | luau | 1.2.0   |
    When I run "neoc add https://cdn.example.com/neoc/other/"
    Then it fails saying "https://cdn.example.com/neoc/other/ does not exist, or is private"

  Scenario: A private repository looks like a missing one until I sign in
    Given github:acme/secret-sauce is private, readable with the token "t0ken"
    And github:acme/secret-sauce publishes
      | tag    | module | kind |
      | v1.0.0 | sauce  | luau |
    When I run "neoc add github:acme/secret-sauce"
    Then it fails saying "github:acme/secret-sauce does not exist, or is private"
    And the fix is "if it is private, sign in with `gh auth login` or set NEOC_TOKEN_GITHUB_COM"

  Scenario: A token for the host reads a private repository
    Given github:acme/secret-sauce is private, readable with the token "t0ken"
    And github:acme/secret-sauce publishes
      | tag    | module | kind |
      | v1.0.0 | sauce  | luau |
    And NEOC_TOKEN_GITHUB_COM is set to "t0ken"
    When I run "neoc add github:acme/secret-sauce"
    Then it succeeds
    And neoc.lock has sauce 1.0.0 from github:acme/secret-sauce

  Scenario: A token the host refuses is reported as the token's problem
    Given github:acme/secret-sauce is private, readable with the token "t0ken"
    And github:acme/secret-sauce publishes
      | tag    | module | kind |
      | v1.0.0 | sauce  | luau |
    And NEOC_TOKEN_GITHUB_COM is set to "expired"
    When I run "neoc add github:acme/secret-sauce"
    Then it fails saying "github.com refused the token in NEOC_TOKEN_GITHUB_COM"

  Scenario: A self-hosted host has its own token variable
    Given gitlab+https://gitlab.example.com/platform/sauce is private, readable with the token "glpat"
    And gitlab+https://gitlab.example.com/platform/sauce publishes
      | tag    | module | kind |
      | v1.0.0 | sauce  | luau |
    When I run "neoc add gitlab+https://gitlab.example.com/platform/sauce"
    Then it fails saying "does not exist, or is private"
    And the fix is "set NEOC_TOKEN_GITLAB_EXAMPLE_COM"

  Scenario: A host that cannot be reached
    Given github:flying-dice/neoc-vnd-simd-json cannot be reached
    When I run "neoc add github:flying-dice/neoc-vnd-simd-json"
    Then it fails saying "cannot reach github.com to read github:flying-dice/neoc-vnd-simd-json"
    And the fix is "check the network, or configure a mirror"
