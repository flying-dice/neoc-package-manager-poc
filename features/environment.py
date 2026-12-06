"""The spec's hooks. The neoc under test is handed in as SPEC_NEOC, the command that runs it.

    SPEC_NEOC="python3 -m neoc_resolver" behave          # the reference implementation
    ./spec.sh                                             # the same, with coverage

Each scenario gets its own scratch folder: a project folder, a NEOC_HOME (store and user config), a world file
describing what remote sources publish, and a log of every read and download.
"""

from __future__ import annotations

import os
import shlex
import shutil
import tempfile
from pathlib import Path


def before_all(context):
    command = os.environ.get("SPEC_NEOC")
    if not command:
        raise SystemExit("SPEC_NEOC is not set: run the spec with ./spec.sh (or SPEC_NEOC=\"python3 -m neoc_resolver\" behave)")
    context.neoc = shlex.split(command)
    os.umask(0o022)  # neoc runs under the usual umask, so scenarios about file permissions mean the same everywhere


def before_scenario(context, scenario):
    context.scratch = Path(tempfile.mkdtemp(prefix="neoc-spec-"))
    context.project = context.scratch / "project"
    context.project.mkdir()
    context.cwd = context.project
    context.home = context.scratch / "home"
    context.home.mkdir()
    context.log = context.scratch / "fetch.log"
    context.world = {"sources": {}, "mirrors": {}, "abis": {}}
    context.extra_env = {"NEOC_VERSION": "0.2.0", "NEOC_TARGET": "aarch64-apple-darwin"}
    context.result = None
    context.snapshot = {}


def after_scenario(context, scenario):
    shutil.rmtree(context.scratch, ignore_errors=True)
