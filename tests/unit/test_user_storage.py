import json
from pathlib import Path

import pytest

from reexist.cli.app import run_cli


@pytest.fixture
def storage(tmp_path, monkeypatch):
    for key in ("REEXIST_DB_PATH", "REEXIST_STORAGE_DIR"):
        monkeypatch.delenv(key, raising=False)
    for key in ("LOCALAPPDATA", "XDG_DATA_HOME", "USERPROFILE", "HOME"):
        monkeypatch.setenv(key, str(tmp_path / "user"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "user")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def show(capsys, *args):
    assert run_cli([*args, "profile", "show", "--json"]) == 0
    return json.loads(capsys.readouterr().out)["languages"]


def save(capsys, language, *args):
    assert run_cli([*args, "profile", "set", "--language", language, "--json"]) == 0
    capsys.readouterr()


def test_profile_across_directories(storage, monkeypatch, capsys):
    save(capsys, "Go")
    other = storage / "other"
    other.mkdir()
    monkeypatch.chdir(other)
    assert show(capsys) == ["Go"]
    assert not (other / "data").exists()


def test_no_working_directory_database(storage, capsys):
    show(capsys)
    assert not (storage / "data").exists()


def test_migrate_once(storage, capsys):
    legacy = storage / "data/reexist.sqlite3"
    save(capsys, "Python", "--db-path", str(legacy))
    assert run_cli(["profile", "show", "--json"]) == 0
    output = capsys.readouterr()
    assert "migrat" in output.err.lower()
    assert json.loads(output.out)["languages"] == ["Python"]
    save(capsys, "Rust")
    assert show(capsys, "--db-path", str(legacy)) == ["Python"]
    assert show(capsys) == ["Rust"]


def test_existing_destination_wins(storage, capsys):
    save(capsys, "Go")
    save(capsys, "Rust", "--db-path", str(storage / "data/reexist.sqlite3"))
    assert show(capsys) == ["Go"]


def test_explicit_and_environment_paths(storage, monkeypatch, capsys):
    save(capsys, "Go")
    monkeypatch.setenv("REEXIST_DB_PATH", str(storage / "env.db"))
    save(capsys, "Rust")
    save(capsys, "C", "--db-path", str(storage / "flag.db"))
    assert show(capsys) == ["Rust"]
    assert show(capsys, "--db-path", str(storage / "flag.db")) == ["C"]
    monkeypatch.delenv("REEXIST_DB_PATH")
    assert show(capsys) == ["Go"]


def test_invalid_inspect_does_not_migrate(storage, monkeypatch, capsys):
    save(capsys, "Python", "--db-path", str(storage / "data/reexist.sqlite3"))
    monkeypatch.setenv("GITHUB_TOKEN", "invalid\nvalue")
    assert run_cli(["afterlife", "inspect", "org/tool", "--json"]) == 2
    assert "error" in json.loads(capsys.readouterr().err)
    assert not list((storage / "user").rglob("*.sqlite3"))
