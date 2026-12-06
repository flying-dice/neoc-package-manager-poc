"""Steps: they set up what sources publish and what is on disk, run neoc, and read what it printed and wrote.

They reach neoc only as a command (SPEC_NEOC) and judge results from its output and the files it leaves, read here
with tomllib and the filesystem, never with neoc's own code.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path

from behave import given, then, when

ABI = "neoc-module/1 luau/0.705 mlua/0.12.2+neoc{}"


# --- running neoc ---------------------------------------------------------------------------------------------------


@dataclass
class Result:
    code: int
    out: str
    err: str


def _abi(context, version: str) -> str:
    return context.world["abis"].get(version, ABI.format(version))


def _env(context) -> dict:
    (context.scratch / "world.json").write_text(json.dumps(context.world))
    env = {k: v for k, v in os.environ.items() if not k.startswith(("NEOC_", "LUA_"))}
    env.update({
        "NEOC_WORLD": str(context.scratch / "world.json"),
        "NEOC_HOME": str(context.home),
        "NEOC_LOG": str(context.log),
    })
    env.update(context.extra_env)
    return env


def run_neoc(context, command: str, answer: str | None = None) -> Result:
    argv = shlex.split(command)
    assert argv and argv[0] == "neoc", f"a command starts with neoc: {command}"
    proc = subprocess.run(
        context.neoc + argv[1:],
        cwd=context.cwd,
        env=_env(context),
        input=(answer + "\n") if answer is not None else "",
        capture_output=True,
        text=True,
    )
    for printed in (proc.stdout, proc.stderr):  # input never crashes neoc, whatever the command says after
        assert "Traceback (most recent call last)" not in printed, f"neoc crashed on {command}:\n{printed}"
    return Result(proc.returncode, proc.stdout, proc.stderr)


def _snapshot(context):
    context.snapshot = {
        name: (context.project / name).read_bytes() if (context.project / name).is_file() else None
        for name in ("neoc.toml", "neoc.lock")
    }
    context.log.write_text("")


def _result(context) -> Result:
    assert context.result is not None, "no command has run"
    return context.result


def _show(result: Result) -> str:
    return f"\n--- exit {result.code}\n--- stdout\n{result.out}--- stderr\n{result.err}"


# --- the world: what sources publish -------------------------------------------------------------------------------


def _split(cell: str) -> list[str]:
    return [part.strip() for part in re.split(r"[,;]", cell or "") if part.strip()]


def _module_row(row, columns) -> dict:
    get = lambda key, default="": (row[key].strip() if key in columns and row[key] is not None else default)  # noqa: E731
    kind = get("kind", "native")
    module = {"name": get("module"), "kind": kind}
    tag = get("tag")
    version = get("version") or re.sub(r"^(?:[A-Za-z_][A-Za-z0-9_]*-)?v", "", tag)
    module["version"] = version
    deps = {}
    for part in [p.strip() for p in get("depends on").split(";") if p.strip()]:
        name, _, source = part.partition("=")
        deps[name.strip()] = source.strip()
    module["dependencies"] = deps
    if kind == "native":
        module["targets"] = _split(get("platforms", "aarch64-apple-darwin, x86_64-unknown-linux-gnu"))
        module["neoc"] = _split(get("neoc", "0.2.0"))
    else:
        module["files"] = _split(get("files", "init.luau"))
    return module


@given("{source} publishes")
def publishes(context, source):
    entry = context.world["sources"].setdefault(source, {"releases": []})
    columns = context.table.headings
    for row in context.table:
        tag = row["tag"].strip()
        release = next((r for r in entry["releases"] if r["tag"] == tag), None)
        if release is None:
            release = {"tag": tag, "modules": [], "commit": f"c0ffee{len(entry['releases'])}"}
            entry["releases"].append(release)
        if "yanked" in columns and row["yanked"].strip() == "yes":
            release["yanked"] = True
        if "index" in columns and row["index"].strip() == "missing":
            release["no_index"] = True
        if row["module"].strip():
            release["modules"].append(_module_row(row, columns))


@given('the https folder {url} holds')
def folder_holds(context, url):
    modules = [_module_row(row, context.table.headings) for row in context.table]
    context.world["sources"][url] = {"release": {"tag": "v" + modules[0]["version"], "modules": modules}}


@given('{source} is private, readable with the token "{token}"')
def private(context, source, token):
    entry = context.world["sources"].setdefault(source, {"releases": []})
    entry.update({"private": True, "token": token})


@given('{variable} is set to "{value}"')
def set_env(context, variable, value):
    context.extra_env[variable] = value


@given("release {tag} of {source} has had its files replaced")
def replaced(context, tag, source):
    next(r for r in context.world["sources"][source]["releases"] if r["tag"] == tag)["replaced"] = True


@given("release {tag} of {source} has moved to commit {commit}")
def moved(context, tag, source, commit):
    next(r for r in context.world["sources"][source]["releases"] if r["tag"] == tag)["commit"] = commit


@given("release {tag} of {source} has been deleted")
def deleted(context, tag, source):
    releases = context.world["sources"][source]["releases"]
    releases[:] = [r for r in releases if r["tag"] != tag]


@given("release {tag} of {source} is yanked")
def yanked(context, tag, source):
    next(r for r in context.world["sources"][source]["releases"] if r["tag"] == tag)["yanked"] = True


@given("{source} cannot be reached")
def unreachable(context, source):
    context.world["sources"][source]["unreachable"] = True


@given("the mirror {url} has a copy of {source} with altered files")
def mirror_altered(context, url, source):
    context.world["mirrors"].setdefault(url, {"tamper": [], "missing": []})["tamper"].append(source)


@given("the mirror {url} has a copy of {source}")
def mirror_copy(context, url, source):
    context.world["mirrors"].setdefault(url, {"tamper": [], "missing": []})


@given("the mirror {url} has no copy of {source}")
def mirror_missing(context, url, source):
    context.world["mirrors"].setdefault(url, {"tamper": [], "missing": []})["missing"].append(source)


@given('my user config has the mirror "{prefix}" = "{url}"')
def user_mirror(context, prefix, url):
    config = context.home / "config.toml"
    text = config.read_text() if config.exists() else "[mirrors]\n"
    config.write_text(text + f'"{prefix}" = "{url}"\n')


@given("this machine is {target} running neoc {version}")
def machine(context, target, version):
    context.extra_env.update({"NEOC_TARGET": target, "NEOC_VERSION": version})


@given("neoc {newer} builds native modules the same way as neoc {older}")
def same_abi(context, newer, older):
    context.world["abis"][newer] = _abi(context, older)


# --- files on disk ---------------------------------------------------------------------------------------------------


def _path(context, relative: str) -> Path:
    return (context.project / relative).resolve()


@given("neoc.toml holds {lines}")
def toml_holds(context, lines):
    (context.project / "neoc.toml").write_text(lines + "\n")


@given("an earlier fetch was interrupted, leaving half-written modules in the store")
def interrupted(context):
    lock = tomllib.loads((context.project / "neoc.lock").read_text())
    target = context.extra_env["NEOC_TARGET"]
    for package in lock["package"]:
        for build in package["builds"]:
            if build["target"] in (target, "any"):
                for name in (build["sha256"], build["sha256"] + ".partial"):
                    folder = context.home / "store" / name
                    folder.mkdir(parents=True, exist_ok=True)
                    (folder / "half").write_text("half-written\n")


@given("neoc.toml contains")
def toml_contains(context):
    (context.project / "neoc.toml").write_text(context.text.strip() + "\n")


@given('the file "{relative}" contains')
def file_contains(context, relative):
    path = _path(context, relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(context.text + "\n")


@given('the file "{relative}" holds bytes that are not UTF-8 text')
def not_utf8(context, relative):
    path = _path(context, relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"name = \"\xff\xfe\"\n")


@given('the file "{relative}" is nested {depth:d} levels deep')
def nested_file(context, relative, depth):
    path = _path(context, relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(("[" * depth + "]" * depth) if path.suffix == ".json" else f"a = {'[' * depth}{']' * depth}\n")


@given('the file "{relative}" exists')
def file_exists(context, relative):
    path = _path(context, relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("-- a file\n")


@given('someone edited "{relative}", replacing "{old}" with "{new}"')
def edited_file(context, relative, old, new):
    path = _path(context, relative)
    text = path.read_text()
    assert old in text, f"{relative} does not contain {old!r}:\n{text}"
    path.write_text(text.replace(old, new))


@given('"{relative}" was replaced by a link to "{target}"')
def replaced_by_link(context, relative, target):
    import shutil

    path = context.project / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)
    path.symlink_to(target, target_is_directory=True)


@given('the file "{relative}" was deleted')
def file_deleted(context, relative):
    _path(context, relative).unlink()


@given('neoc.lock ends just before "{text}"')
def lock_cut_before(context, text):
    path = context.project / "neoc.lock"
    content = path.read_text()
    assert text in content, f"neoc.lock does not contain {text!r}"
    path.write_text(content[: content.index(text)])


@given('neoc.lock ends just after "{text}"')
def lock_cut_after(context, text):
    path = context.project / "neoc.lock"
    content = path.read_text()
    assert text in content, f"neoc.lock does not contain {text!r}"
    path.write_text(content[: content.index(text) + len(text)] + "\n")


@given('a native library "{file}" built for neoc {version} is in "{folder}"')
def native_library(context, file, version, folder):
    path = _path(context, folder) / file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x7fELF fake library\x00" + _abi(context, version).encode() + b"\x00")


@given('a library "{file}" that is not a neoc module is in "{folder}"')
def foreign_library(context, file, folder):
    path = _path(context, folder) / file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x7fELF some other library\x00")


@given('a Luau module {name} with the files {files} is in "{folder}"')
def luau_module(context, name, files, folder):
    root = _path(context, folder)
    root.mkdir(parents=True, exist_ok=True)
    for file in _split(files):
        (root / file).parent.mkdir(parents=True, exist_ok=True)
        (root / file).write_text(f"-- {name}: {file}\n")
    (root / "neoc.toml").write_text(f'[module]\nname = "{name}"\n')


@given('a Luau module {name} with the same files as the one in "{other}" is in "{folder}"')
def luau_module_copy(context, name, other, folder):
    source, root = _path(context, other), _path(context, folder)
    for file in source.rglob("*.luau"):
        target = root / file.relative_to(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(file.read_bytes())
    (root / "neoc.toml").write_text(f'[module]\nname = "{name}"\n')


@given('the module in "{folder}" depends on {name} = "{source}"')
def local_depends(context, folder, name, source):
    path = _path(context, folder) / "neoc.toml"
    text = path.read_text() if path.exists() else ""
    line = f'{name} = "{source}"\n'
    if "[dependencies]" not in text:
        text += "\n[dependencies]\n"
    kept = [old for old in text.splitlines(keepends=True) if not old.startswith(f"{name} = ")]
    path.write_text("".join(kept) + line)  # a module named again has its range changed


@given('I am in the folder "{relative}"')
def in_folder(context, relative):
    context.cwd = _path(context, relative)
    context.cwd.mkdir(parents=True, exist_ok=True)


@given('the folder "{relative}" was moved to "{target}"')
def folder_moved(context, relative, target):
    source = Path(os.path.normpath(_path(context, relative)))
    destination = Path(os.path.normpath(context.project / target))  # "..": the project itself may be what moves
    destination.parent.mkdir(parents=True, exist_ok=True)
    source.rename(destination)
    if context.cwd == source or source in context.cwd.parents:
        context.cwd = destination / context.cwd.relative_to(source)


@given('neoc.toml points {name} at the absolute path of "{relative}"')
def toml_absolute(context, name, relative):
    (context.cwd / "neoc.toml").write_text(f'[dependencies]\n{name} = "file://{_path(context, relative)}"\n')


@given("the store is empty")
def empty_store(context):
    import shutil

    shutil.rmtree(context.home / "store", ignore_errors=True)


@given('I ran "{command}" and answered "{answer}"')
def ran_answered(context, command, answer):
    result = run_neoc(context, command, answer)
    assert result.code == 0, _show(result)


@given('I ran "{command}"')
def ran(context, command):
    result = run_neoc(context, command)
    assert result.code == 0, _show(result)


# --- the one action -------------------------------------------------------------------------------------------------


@when('I run "{command}" and answer "{answer}"')
def i_run_answer(context, command, answer):
    _snapshot(context)
    context.result = run_neoc(context, command, answer)


@when('I run "{command}"')
def i_run(context, command):
    _snapshot(context)
    context.result = run_neoc(context, command)


@when('{count:d} runs of "{command}" start at once, {rounds:d} times over, each time from an empty store')
def runs_at_once(context, count, command, rounds):
    import shutil

    _snapshot(context)
    argv = shlex.split(command)
    assert argv and argv[0] == "neoc", f"a command starts with neoc: {command}"
    env = _env(context)
    context.results = []
    for _ in range(rounds):
        shutil.rmtree(context.home / "store", ignore_errors=True)
        procs = [
            subprocess.Popen(context.neoc + argv[1:], cwd=context.cwd, env=env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            for _ in range(count)
        ]
        for p in procs:
            out, err = p.communicate()
            context.results.append(Result(p.returncode, out, err))
    context.result = context.results[-1]


@when("the project's code requires \"{name}\"")
def project_requires(context, name):
    _snapshot(context)
    context.result = run_neoc(context, f"neoc require {shlex.quote(name)}")


@when("the project's code requires an empty name")
def project_requires_empty(context):
    _snapshot(context)
    context.result = run_neoc(context, "neoc require ''")


@when("the project's code requires \"{name}\", allowing {allow}")
def project_requires_allowing(context, name, allow):
    _snapshot(context)
    context.result = run_neoc(context, f"neoc require {shlex.quote(name)} --allow {allow}")


@when("the code of {module} requires \"{name}\"")
def module_requires(context, module, name):
    _snapshot(context)
    context.result = run_neoc(context, f"neoc require {shlex.quote(name)} --from {module}")


@when('the app in "{folder}" requires "{name}"')
def app_requires(context, folder, name):
    _snapshot(context)
    context.result = run_neoc(context, f"neoc require {shlex.quote(name)} --app {folder}")


@when('the app in "{folder}" requires "{name}", allowing {allow}')
def app_requires_allowing(context, folder, name, allow):
    _snapshot(context)
    context.result = run_neoc(context, f"neoc require {shlex.quote(name)} --app {folder} --allow {allow}")


# --- what is observed ------------------------------------------------------------------------------------------------


@then("it succeeds")
def succeeds(context):
    result = _result(context)
    assert result.code == 0, _show(result)


@then("every run succeeds")
def every_run_succeeds(context):
    failed = [r for r in context.results if r.code != 0]
    assert not failed, f"{len(failed)} of {len(context.results)} failed:" + "".join(_show(r) for r in failed[:2])


@then("the store holds nothing half-written")
def store_clean(context):
    entries = sorted(p.name for p in (context.home / "store").iterdir())
    stray = [e for e in entries if not re.fullmatch(r"[0-9a-f]{64}", e)]
    assert not stray, f"the store holds {stray}"


@then('running "{command}" again downloads nothing')
def again_downloads_nothing(context, command):
    context.log.write_text("")
    result = run_neoc(context, command)
    assert result.code == 0, _show(result)
    downloads = [line for line in _log(context) if line.startswith("download ")]
    assert not downloads, f"downloaded: {downloads}"


@then('it fails saying "{text}"')
def fails_saying(context, text):
    result = _result(context)
    assert result.code != 0, _show(result)
    flat = " ".join(result.err.split())
    assert " ".join(text.split()) in flat, f"expected the error to say {text!r}" + _show(result)


@then('the fix is "{text}"')
def fix_is(context, text):
    result = _result(context)
    fix = next((line.strip()[len("fix: "):] for line in result.err.splitlines() if line.strip().startswith("fix: ")), None)
    assert fix is not None and text in fix, f"expected the fix {text!r}" + _show(result)


@then("the output says")
def output_says(context):
    result = _result(context)
    lines = [line.rstrip() for line in result.out.splitlines()]
    at = 0
    for expected in [line.rstrip() for line in context.text.splitlines() if line.strip()]:
        while at < len(lines) and lines[at].strip() != expected.strip():
            at += 1
        assert at < len(lines), f"expected, in order, the line {expected!r}" + _show(result)
        at += 1


@then('the output mentions "{text}"')
def output_mentions(context, text):
    result = _result(context)
    assert text in result.out, f"expected {text!r} in the output" + _show(result)


@then('the output does not mention "{text}"')
def output_not_mentions(context, text):
    result = _result(context)
    assert text not in result.out, f"did not expect {text!r} in the output" + _show(result)


@then('nothing neoc printed shows "{text}"')
def printed_nothing_of(context, text):
    result = _result(context)
    assert text not in result.out and text not in result.err, f"{text!r} was printed" + _show(result)


@then("neoc.toml is")
def toml_is(context):
    actual = (context.project / "neoc.toml").read_text()
    assert actual.strip() == context.text.strip(), f"neoc.toml is:\n{actual}"


@then("neoc.toml is unchanged")
def toml_unchanged(context):
    path = context.project / "neoc.toml"
    now = path.read_bytes() if path.is_file() else None
    assert now == context.snapshot.get("neoc.toml"), f"neoc.toml changed to:\n{now!r}"


@then("neoc.lock is unchanged")
def lock_unchanged(context):
    path = context.project / "neoc.lock"
    now = path.read_bytes() if path.is_file() else None
    assert now == context.snapshot.get("neoc.lock"), "neoc.lock changed"


@then("there is no neoc.toml")
def no_toml(context):
    assert not (context.project / "neoc.toml").exists()


def _lock(context) -> dict:
    path = context.project / "neoc.lock"
    assert path.exists(), "there is no neoc.lock" + _show(_result(context))
    return tomllib.loads(path.read_text())


@then("neoc.lock has {name} at {versions}")
def lock_versions(context, name, versions):
    found = sorted(p["version"] for p in _lock(context).get("package", []) if p["name"] == name)
    assert found == sorted(_split(versions)), f"neoc.lock has {name} at {found}"


@then('neoc.lock has {name} {version} from the folder "{relative}"')
def lock_has_local(context, name, version, relative):
    source = "file:" + os.path.relpath(_path(context, relative), context.project.resolve())
    found = [(p["name"], p["version"], p["source"]) for p in _lock(context).get("package", [])]
    assert (name, version, source) in found, f"neoc.lock has {found}"


@then("neoc.lock has {name} {version} from {source}")
def lock_has(context, name, version, source):
    found = [(p["name"], p["version"], p["source"]) for p in _lock(context).get("package", [])]
    assert (name, version, source) in found, f"neoc.lock has {found}"


@then("neoc.lock does not have {name}")
def lock_lacks(context, name):
    found = [p["name"] for p in _lock(context).get("package", [])]
    assert name not in found, f"neoc.lock has {found}"


@then("neoc.lock records {name} at commit {commit}")
def lock_commit(context, name, commit):
    package = next(p for p in _lock(context)["package"] if p["name"] == name)
    assert package.get("commit") == commit, f"{name} is at commit {package.get('commit')!r}"


@then('"{relative}" says it has {name} from "{source}"')
def lock_file_has_source(context, relative, name, source):
    found = [p["source"] for p in tomllib.loads(_path(context, relative).read_text()).get("package", []) if p["name"] == name]
    assert found == [source], f"{relative} has {name} from {found}"


@then('"{relative}" says {name}\'s files are in the app\'s lib folder')
def app_lock_path(context, relative, name):
    package = next(p for p in tomllib.loads(_path(context, relative).read_text())["package"] if p["name"] == name)
    assert re.fullmatch(r"lib/[0-9a-f]{64}", package.get("path", "")), f"{name}'s path is {package.get('path')!r}"


@then("neoc.lock lists the files {files} for {name}")
def lock_files(context, files, name):
    package = next(p for p in _lock(context)["package"] if p["name"] == name)
    assert package.get("luau_files") == _split(files), f"{name} lists {package.get('luau_files')}"


@then("neoc.lock has builds of {name} for {targets}")
def lock_builds(context, name, targets):
    package = next(p for p in _lock(context)["package"] if p["name"] == name)
    have = sorted(b["target"] for b in package["builds"])
    assert have == sorted(_split(targets)), f"{name} has builds for {have}"


@then("neoc.lock records the permission for {name} as {source}")
def lock_grant(context, name, source):
    grants = _lock(context).get("grants", {})
    assert grants.get(name) == source, f"grants are {grants}"


@then("neoc.lock records no permission for {name}")
def lock_no_grant(context, name):
    grants = _lock(context).get("grants", {})
    assert name not in grants, f"grants are {grants}"


@then("it loads {name} {version} from {source}")
def loads_from(context, name, version, source):
    result = _result(context)
    assert result.code == 0, _show(result)
    assert f"from {name} {version}, {source}" in result.out, f"expected {name} {version} from {source}" + _show(result)


@then("it loads the Luau file {file} of {name} {version}")
def loads_luau_file(context, file, name, version):
    result = _result(context)
    assert result.code == 0, _show(result)
    match = re.search(r"loaded \S+: (\S+) from (\S+) (\S+),", result.out)
    assert match and match[1].endswith("/" + file) and match[2] == name and match[3] == version, _show(result)


@then('it loads "{relative}" through {searcher}')
def loads_path(context, relative, searcher):
    result = _result(context)
    assert result.code == 0, _show(result)
    match = re.search(r"loaded \S+: (\S+)(?: \((\S+)\))? via (\S+)", result.out)
    assert match, _show(result)
    assert Path(match[1]).resolve() == _path(context, relative) or match[1] == relative, f"loaded {match[1]}" + _show(result)
    assert match[3] == searcher, f"through {match[3]}" + _show(result)


@then('it loads "{relative}"')
def loads_file(context, relative):
    result = _result(context)
    assert result.code == 0, _show(result)
    match = re.search(r"loaded \S+: (\S+)", result.out)
    assert match and Path(match[1]).resolve() == _path(context, relative), f"expected {relative}" + _show(result)


@then('the file it loads says "{text}"')
def loaded_file_says(context, text):
    result = _result(context)
    match = re.search(r"loaded \S+: (\S+)", result.out)
    assert match, _show(result)
    content = Path(match[1]).read_text()
    assert text in content, f"{match[1]} holds {content!r}" + _show(result)


@then("its entry point is {symbol}")
def entry_point(context, symbol):
    result = _result(context)
    assert f"({symbol})" in result.out, f"expected entry point {symbol}" + _show(result)


@then("it is a built-in module")
def builtin(context):
    result = _result(context)
    assert result.code == 0 and ": built in" in result.out, _show(result)


def _log(context) -> list[str]:
    return context.log.read_text().splitlines() if context.log.exists() else []


@then("nothing was downloaded")
def nothing_downloaded(context):
    downloads = [line for line in _log(context) if line.startswith("download ")]
    assert not downloads, f"downloaded: {downloads}"


@then("nothing was read from the network")
def nothing_read(context):
    assert not _log(context), f"network: {_log(context)}"


@then("{source} was read through {place}")
def read_through(context, source, place):
    assert f"read {source} via {place}" in _log(context), f"network: {_log(context)}"


@then("{name} {version} was downloaded through {place}")
def downloaded_through(context, name, version, place):
    assert any(line.startswith(f"download {name} {version} ") and line.endswith(f"via {place}") for line in _log(context)), f"network: {_log(context)}"


@then('the folder "{relative}" holds')
def folder_holds_files(context, relative):
    root = _path(context, relative)
    have = sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())
    want = sorted(line.strip() for line in context.text.splitlines() if line.strip())
    assert have == want, f"{relative} holds {have}"


@then('the file "{relative}" is still there')
def file_still_there(context, relative):
    assert _path(context, relative).is_file(), f"{relative} is gone" + _show(_result(context))


@then('the file "{relative}" no longer says "{text}"')
def file_no_longer_says(context, relative, text):
    content = _path(context, relative).read_text()
    assert text not in content, f"{relative} still says {text!r}: {content!r}" + _show(_result(context))


@then('"{relative}" is not a link')
def not_a_link(context, relative):
    path = context.project / relative
    assert path.exists() and not path.is_symlink(), f"{relative} is a link or missing" + _show(_result(context))


@then('there is no file "{relative}"')
def no_file(context, relative):
    assert not _path(context, relative).exists(), f"{relative} exists" + _show(_result(context))


@then('the folder "{relative}" has nothing in it but {names}')
def folder_only(context, relative, names):
    have = sorted(p.name for p in _path(context, relative).iterdir())
    assert have == sorted(_split(names)), f"{relative} has {have}" + _show(_result(context))


@then('"{relative}" can be read by everyone')
def readable_by_everyone(context, relative):
    path = _path(context, relative)
    mode = path.stat().st_mode & 0o777
    wanted = 0o555 if path.is_dir() else 0o444
    assert mode & wanted == wanted, f"{relative} has mode {oct(mode)}" + _show(_result(context))


@then('"{relative}" says {key} = "{value}"')
def toml_file_says(context, relative, key, value):
    data = tomllib.loads(_path(context, relative).read_text())
    assert str(data.get(key)) == value, f"{relative} has {key} = {data.get(key)!r}"
