import re
from pathlib import Path

import biodbcore

ROOT = Path(__file__).parent.parent


def test_conda_recipe_matches_the_package():
    meta = (ROOT / "conda/meta.yaml").read_text()
    assert f'version: "{biodbcore.__version__}"' in meta
    assert "python >=3.11" in meta
    setup = (ROOT / "setup.py").read_text()
    requirements = re.findall(r'"(\w[\w-]*>=[\d.]+)"', setup)
    assert requirements == ["requests>=2.32", "filelock>=3.13"]
    for requirement in requirements:
        name, version = requirement.split(">=")
        assert f"{name} >={version}" in meta


def test_docker_image_runs_biodbcore():
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert 'ENTRYPOINT ["biodbcore"]' in dockerfile
    assert dockerfile.startswith("FROM python:3.12-slim")
