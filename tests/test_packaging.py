import re
from pathlib import Path

import biodbcore

ROOT = Path(__file__).parent.parent


def test_conda_recipe_matches_the_package():
    meta = (ROOT / "conda/meta.yaml").read_text()
    assert f'version: "{biodbcore.__version__}"' in meta
    assert "python >=3.11" in meta
    setup = (ROOT / "setup.py").read_text()
    block = re.search(r"install_requires=\[(.*?)\]", setup, re.S).group(1)
    requirements = re.findall(r'"([^"]+)"', block)
    assert requirements == ["requests>=2.32", "filelock>=3.13", "mcp>=2.4.1,<3", "anyio>=4.9", "pydantic>=2.12"]
    for requirement in requirements:
        name, version = requirement.split(">=")
        assert f"- {name} >={version}\n" in meta


def test_docker_image_runs_biodbcore():
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert 'ENTRYPOINT ["biodbcore"]' in dockerfile
    assert dockerfile.startswith("FROM python:3.12-slim")
    assert "apt-get install -y --no-install-recommends ncbi-blast+" in dockerfile


def test_readme_links_work_on_pypi():
    readme = (ROOT / "README.md").read_text()
    targets = re.findall(r"\]\(([^)]+)\)", readme) + re.findall(r'src="([^"]+)"', readme)
    assert targets
    for target in targets:
        assert target.startswith("https://"), target
