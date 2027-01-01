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


def job(text, name):
    lines = []
    for line in text.split(f"\n  {name}:\n", 1)[1].splitlines():
        if line.startswith("  ") and not line.startswith("    "):
            break
        lines.append(line)
    return "\n".join(lines)


def test_publishing_runs_only_on_a_version_tag_after_the_tests():
    for name in PUBLISHING:
        text = (WORKFLOWS / name).read_text()
        assert on_block(text) == 'push:\n    tags: ["v*"]', name
        assert "uses: ./.github/workflows/test.yml" in job(text, "test"), name
        publish = job(text, "publish")
        assert "needs: test" in publish, name
        assert "if: startsWith(github.ref, 'refs/tags/v')" in publish, name
        assert "cancel-in-progress: false" in text, name
        assert "publish-${{ github.ref_name }}" in text, name


def test_no_step_deletes_or_overwrites_a_published_version():
    for name in PUBLISHING:
        text = (WORKFLOWS / name).read_text()
        for word in ("--force", "delete", "github.sha", "remove"):
            assert word not in text, (name, word)
    docker = (WORKFLOWS / "docker-publish.yml").read_text()
    assert "never overwritten" in docker
    assert 'grep -q "no such manifest"' in docker


def test_tests_run_on_python_3_11_to_3_14():
    text = (WORKFLOWS / "test.yml").read_text()
    assert 'python-version: ["3.11", "3.12", "3.13", "3.14"]' in text
    assert "workflow_call:" in text and "pull_request:" in text


def test_every_job_has_a_time_limit():
    for path in WORKFLOWS.glob("*.yml"):
        text = path.read_text()
        for name in ("publish", "test", "tooluniverse"):
            if f"\n  {name}:\n" in text and "uses: ./" not in job(text, name):
                assert "timeout-minutes:" in job(text, name), (path.name, name)


def test_publishing_actions_are_pinned_to_a_commit():
    import re

    for name in PUBLISHING:
        for action in re.findall(r"uses: ([^.\s][^\s]*)", (WORKFLOWS / name).read_text()):
            assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", action), (name, action)


def test_version_checks_match_fixed_text():
    for name in PUBLISHING:
        text = (WORKFLOWS / name).read_text()
        assert "grep -Fqx" in text and 'grep -q "^' not in text, name


def test_conda_refuses_a_published_version():
    text = (WORKFLOWS / "conda-publish.yml").read_text()
    assert "api.anaconda.org/package/luppo/biodbcore" in text and "never overwritten" in text


def test_the_arm64_image_is_built_with_qemu():
    text = (WORKFLOWS / "docker-publish.yml").read_text()
    assert "linux/arm64" in text and text.index("docker/setup-qemu-action") < text.index("docker/setup-buildx-action")


def test_a_pull_request_push_runs_the_tests_once():
    assert on_block((WORKFLOWS / "test.yml").read_text()).startswith("push:\n    branches: [master]\n  pull_request:")


def _version_check(tmp_path, jq_status):
    import subprocess

    text = (WORKFLOWS / "conda-publish.yml").read_text()
    block = text.split("- name: Refuse to overwrite a published version\n        run: |\n", 1)[1].split("\n\n", 1)[0]
    script = "\n".join(line.removeprefix("          ") for line in block.splitlines())
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / "curl").write_text("#!/bin/sh\necho '{}' > package.json\nprintf 200\n")
    (tools / "jq").write_text(f"#!/bin/sh\nexit {jq_status}\n")
    for tool in ("curl", "jq"):
        (tools / tool).chmod(0o755)
    env = {"PATH": f"{tools}:/usr/bin:/bin", "GITHUB_REF_NAME": "v9.9.9"}
    return subprocess.run(["sh", "-e", "-c", script], cwd=tmp_path, env=env, capture_output=True, text=True)


def test_conda_stops_when_the_version_list_cannot_be_read(tmp_path):
    for status in (1, 2, 4, 5):
        (tmp_path / str(status)).mkdir()
        result = _version_check(tmp_path / str(status), status)
        assert result.returncode == 1, status
        assert "Could not read the version list" in result.stderr
