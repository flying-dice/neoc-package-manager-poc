Feature: Choose versions with Cargo's ranges
  As a developer who also writes Rust
  I want version ranges to mean what they mean in Cargo.toml
  So that a range I write once keeps meaning the same thing in both places

  Background:
    Given this machine is aarch64-apple-darwin running neoc 0.2.0
    And github:acme/fast-hash publishes
      | tag           | module    | kind |
      | v0.0.3        | fast_hash | luau |
      | v0.0.4        | fast_hash | luau |
      | v0.9.0        | fast_hash | luau |
      | v1.0.0        | fast_hash | luau |
      | v1.2.3        | fast_hash | luau |
      | v1.4.0        | fast_hash | luau |
      | v1.5.0-rc.1   | fast_hash | luau |
      | v2.0.0-alpha.1| fast_hash | luau |
      | v2.0.0        | fast_hash | luau |

  Scenario Outline: A range chooses the newest version it allows
    When I run "neoc add 'github:acme/fast-hash#<range>'"
    Then it succeeds
    And neoc.lock has fast_hash <chosen> from github:acme/fast-hash

    Examples: caret, the default
      | range      | chosen |
      | ^1.2       | 1.4.0  |
      | 1.2        | 1.4.0  |
      | ^1         | 1.4.0  |
      | ^0.9       | 0.9.0  |
      | ^1.2.3     | 1.4.0  |
      | ^0.0.3     | 0.0.3  |

    Examples: other operators
      | range        | chosen |
      | ~1.2.3       | 1.2.3  |
      | ~1           | 1.4.0  |
      | =1.0.0       | 1.0.0  |
      | =1.2         | 1.2.3  |
      | >=1.0, <1.3  | 1.2.3  |
      | >1.2.3       | 2.0.0  |
      | <=1.2        | 1.2.3  |
      | <2           | 1.4.0  |
      | *            | 2.0.0  |
      | 1.*          | 1.4.0  |
      | 1.2.x        | 1.2.3  |

    Examples: prereleases only when the range names one of the same version
      | range           | chosen        |
      | ^1.5.0-rc.1     | 1.5.0-rc.1    |
      | =2.0.0-alpha.1  | 2.0.0-alpha.1 |
      | >=1.4.0, <2     | 1.4.0         |

  Scenario Outline: A prerelease past a range's major is never let in by another part of the range
    When I run "neoc add 'github:acme/fast-hash#<range>'"
    Then it fails saying "no version of fast_hash matches <range> (needed by your project)"

    Examples:
      | range                 |
      | ^1, >=2.0.0-alpha.1   |
      | <2, >=2.0.0-alpha.1   |

  Scenario: Without a range the newest release is chosen and a caret range written
    When I run "neoc add github:acme/fast-hash"
    Then it succeeds
    And neoc.toml is
      """
      [dependencies]
      fast_hash = "github:acme/fast-hash#^2.0.0"
      """

  Scenario: A range nothing matches names what there is
    When I run "neoc add github:acme/fast-hash#^3"
    Then it fails saying "no version of fast_hash matches ^3 (needed by your project); available: 2.0.0"
    And the fix is "use a range that includes one of them, such as #^2.0.0"

  Scenario: A source with only prereleases needs a range that asks for one
    Given github:acme/fresh publishes
      | tag          | module | kind |
      | v1.0.0-beta.1| fresh  | luau |
    When I run "neoc add github:acme/fresh"
    Then it fails saying "no version of fresh matches * (needed by your project); available: 1.0.0-beta.1"
    And the fix is "#^1.0.0-beta.1"

  Scenario Outline: A range that is not a Cargo range is refused
    When I run "neoc add 'github:acme/fast-hash#<range>'"
    Then it fails saying "<error>"

    Examples:
      | range     | error                                   |
      | ^01.2     | is not a version comparator             |
      | ^1.*.3    | has a number after a wildcard           |
      | >=1.*     | combines '>=' with a wildcard           |
      | ^1.2-rc.1 | a prerelease needs a full version       |
      | ^1.2,     | has an empty comparator between commas  |
      | ^v1.2     | has a 'v' prefix                        |
      | ^1.2.3-beta.01 | the prerelease part '01' has a leading zero |
      | 1 2       | is not a version comparator             |
      | > = 1     | is not a version comparator             |
      | ^1, <2  | is not a version comparator             |
      | ^ 1      | is not a version comparator             |
      | ^١.٢      | is not a version comparator             |
      | =*        | is not a version comparator             |
      | ^1, x.x   | is not a version comparator             |
      | *, ^1     | is not a version comparator             |
      | 1.2.x-beta | has a prerelease or build after a wildcard |
      | ^18446744073709551616 | is larger than a version number can be |
      | >=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1,>=1 | has more than 32 comparators |

  Scenario: Build metadata is kept but never decides which version is newer
    Given github:acme/stamped publishes
      | tag            | module  | kind |
      | v1.0.0+build.7 | stamped | luau |
    When I run "neoc add github:acme/stamped"
    Then it succeeds
    And neoc.lock has stamped 1.0.0+build.7 from github:acme/stamped
