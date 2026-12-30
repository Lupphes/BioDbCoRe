from pathlib import Path

WORKFLOWS = Path(__file__).parent.parent / ".github/workflows"
PUBLISHING = ("docker-publish.yml", "conda-publish.yml")


def on_block(text):
    lines = text.splitlines()
    start = lines.index("on:")
    block = []
    for line in lines[start + 1 :]:
        if line and not line.startswith(" "):
            break
        block.append(line)
    return "\n".join(block).strip()


def test_publishing_runs_only_on_a_version_tag_after_the_tests():
    for name in PUBLISHING:
        text = (WORKFLOWS / name).read_text()
        assert on_block(text) == 'push:\n    tags: ["v*"]', name
        assert "uses: ./.github/workflows/test.yml" in text, name
        assert "needs: test" in text, name
        assert "if: startsWith(github.ref, 'refs/tags/v')" in text, name


def test_no_step_deletes_or_overwrites_a_published_version():
    for name in PUBLISHING:
        text = (WORKFLOWS / name).read_text()
        for word in ("--force", "delete", "github.sha", "remove"):
            assert word not in text, (name, word)
    assert "never overwritten" in (WORKFLOWS / "docker-publish.yml").read_text()


def test_tests_run_on_python_3_11_to_3_14():
    text = (WORKFLOWS / "test.yml").read_text()
    assert 'python-version: ["3.11", "3.12", "3.13", "3.14"]' in text
    assert "workflow_call:" in text and "pull_request:" in text
