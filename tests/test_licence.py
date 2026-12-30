from pathlib import Path

ROOT = Path(__file__).parent.parent


def test_one_licence_in_all_three_files():
    assert (ROOT / "LICENSE").read_text().splitlines()[0] == "MIT License"
    setup = (ROOT / "setup.py").read_text()
    assert 'license="MIT"' in setup
    assert "License :: OSI Approved :: MIT License" in setup
    assert "  license: MIT\n" in (ROOT / "conda/meta.yaml").read_text()
