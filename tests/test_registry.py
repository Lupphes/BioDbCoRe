import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from biodbcore import registry

PLUGINS = Path(__file__).parent / "plugins"
LIST_SOURCES = "import json; from biodbcore import registry; print(json.dumps(sorted(registry.sources())))"


def pip(*args, check=True):
    env = os.environ | {"PIP_ROOT_USER_ACTION": "ignore"}
    subprocess.run([sys.executable, "-m", "pip", *args, "--quiet"], check=check, env=env)


def listed():
    run = subprocess.run([sys.executable, "-c", LIST_SOURCES], capture_output=True, text=True, check=True)
    return json.loads(run.stdout), run.stderr


@pytest.fixture
def install(tmp_path):
    names = []

    def _install(folder, name):
        target = tmp_path / folder
        shutil.copytree(PLUGINS / folder, target)
        pip("install", "--no-deps", "--no-build-isolation", str(target))
        names.append(name)

    yield _install
    for name in names:
        pip("uninstall", "--yes", name, check=False)


def test_plugin_is_listed_and_absent_after_uninstall(install):
    before, _ = listed()
    assert "test-genomes" not in before
    install("good", "biodbcore-testplugin")
    after, _ = listed()
    assert "test-genomes" in after
    pip("uninstall", "--yes", "biodbcore-testplugin")
    again, _ = listed()
    assert again == before


def test_broken_plugin_warns_once_and_others_still_load(install):
    install("good", "biodbcore-testplugin")
    install("broken", "biodbcore-brokenplugin")
    names, stderr = listed()
    assert "test-genomes" in names
    assert "ncbi-genomes" in names
    assert "broken-source" not in names
    assert stderr.count("broken-source") == 1
    assert "this plugin is broken on purpose" in stderr


def test_item_id_and_sizes():
    from biodbcore.model import Item, Kind, RemoteFile

    files = (
        RemoteFile(url="u1", name="a", bytes=3, md5=None, format="x"),
        RemoteFile(url="u2", name="b", bytes=4, md5="m", format="x"),
    )
    item = Item("ena-reads", "SRR1", Kind.READS, "t", files, details={"base_count": 7})
    assert item.id == "ena-reads:SRR1"
    assert item.total_bytes == 7
    assert item.to_dict()["files"][1]["md5"] == "m"
    assert item.to_dict()["details"]["base_count"] == 7
    unknown = Item("x", "1", Kind.READS, "t", (RemoteFile("u", "a", None, None, "x"),))
    assert unknown.total_bytes is None


def test_cli_lists_and_asks_the_test_plugin(install):
    install("good", "biodbcore-testplugin")
    install("broken", "biodbcore-brokenplugin")
    listed_run = subprocess.run(["biodbcore", "sources"], capture_output=True, text=True)
    assert listed_run.returncode == 0
    assert "test-genomes" in listed_run.stdout and "ncbi-genomes" in listed_run.stdout
    assert listed_run.stderr.count("broken-source") == 1
    found = subprocess.run(["biodbcore", "find", "TEST_1", "--json"], capture_output=True, text=True)
    assert found.returncode == 0
    assert json.loads(found.stdout)["items"][0]["id"] == "test-genomes:TEST_1"


def test_built_in_sources_are_installed():
    assert sorted(registry.sources()) == ["alphafold", "ena-reads", "ena-variants", "ncbi-genomes", "rcsb", "uniprot"]
