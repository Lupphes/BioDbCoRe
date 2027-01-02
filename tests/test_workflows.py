from pathlib import Path

WORKFLOWS = Path(__file__).parent.parent / ".github/workflows"
PUBLISHING = ("docker-publish.yml", "conda-publish.yml", "pypi-publish.yml")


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
    docker = (WORKFLOWS / "docker-publish.yml").read_text()
    assert on_block(docker) == 'push:\n    tags: ["v*"]'
    assert "uses: ./.github/workflows/test.yml" in job(docker, "test")
    assert "needs: test" in job(docker, "publish")
    assert "if: startsWith(github.ref, 'refs/tags/v')" in job(docker, "publish")
    conda = (WORKFLOWS / "conda-publish.yml").read_text()
    assert on_block(conda).startswith('push:\n    tags: ["v*"]\n  workflow_dispatch:\n')
    assert "uses: ./.github/workflows/test.yml" in job(conda, "test")
    assert "ref: ${{ needs.version.outputs.ref }}" in job(conda, "test")
    assert "needs: [version, test]" in job(conda, "publish")
    assert (
        "if: github.event_name == 'workflow_dispatch' || startsWith(github.ref, 'refs/tags/v')" in job(conda, "publish")
    )
    for name, text in (("docker-publish.yml", docker), ("conda-publish.yml", conda)):
        assert "cancel-in-progress: false" in text, name
        assert "github.ref_name }}" in text, name


def test_conda_dispatch_needs_a_tag_and_shares_the_tag_push_group():
    text = (WORKFLOWS / "conda-publish.yml").read_text()
    dispatch = on_block(text).split("workflow_dispatch:\n", 1)[1].split("\n  pull_request:", 1)[0]
    assert "tag:" in dispatch and "required: true" in dispatch
    assert "group: conda-publish-${{ inputs.tag || github.ref_name }}" in text
    assert "INPUT_TAG: ${{ inputs.tag }}" in text
    assert text.count("inputs.tag") == 2


def test_a_pull_request_builds_the_conda_package_without_the_token():
    text = (WORKFLOWS / "conda-publish.yml").read_text()
    paths = on_block(text).split("pull_request:\n", 1)[1]
    assert '- "conda/**"' in paths and '- ".github/workflows/conda-publish.yml"' in paths
    build = job(text, "build")
    assert "if: github.event_name == 'pull_request'" in build
    assert "secrets." not in build and "upload" not in build.replace("--no-anaconda-upload", "")
    assert "if: github.event_name != 'pull_request'" in job(text, "version")


def _run_line(block, step):
    return block.split(f"- name: {step}\n", 1)[1].split("run: ", 1)[1].splitlines()[0]


def test_the_pull_request_build_is_the_publish_build():
    text = (WORKFLOWS / "conda-publish.yml").read_text()
    build, publish = job(text, "build"), job(text, "publish")
    for step in ("Install the build tools", "Build and test the noarch package"):
        assert _run_line(build, step) == _run_line(publish, step), step
    assert build.split("container:", 1)[1].split("\n")[1] == publish.split("container:", 1)[1].split("\n")[1]
    assert "--override-channels --channel conda-forge" in _run_line(publish, "Install the build tools")
    assert "--override-channels --channel conda-forge" in _run_line(publish, "Build and test the noarch package")
    assert "image: condaforge/miniforge3:" in build and "@sha256:" in build


def test_the_token_is_checked_before_the_build_and_only_where_it_is_needed():
    text = (WORKFLOWS / "conda-publish.yml").read_text()
    publish = job(text, "publish")
    order = ["Check the tag against the recipe version", "Check the anaconda.org token", "Build and test", "Upload to"]
    places = [publish.index(f"- name: {step}") for step in order]
    assert places == sorted(places)
    assert text.count("secrets.ANACONDA_TOKEN") == 2
    for step in ("Check the anaconda.org token", "Upload to anaconda.org"):
        part = publish.split(f"- name: {step}", 1)[1]
        assert part.split("run:", 1)[0].count("ANACONDA_API_TOKEN: ${{ secrets.ANACONDA_TOKEN }}") == 1, step
    assert "openalea" not in text
    assert "--label main" in _run_line(publish, "Upload to anaconda.org with the label main")


def _block(step, workflow="conda-publish.yml"):
    text = (WORKFLOWS / workflow).read_text()
    return text.split(f"- name: {step}\n", 1)[1].split("run: |\n", 1)[1].split("\n\n", 1)[0]


def _script(step, env, tools, tmp_path, workflow="conda-publish.yml"):
    import subprocess

    script = "\n".join(line.removeprefix("          ") for line in _block(step, workflow).splitlines())
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for tool, body in tools.items():
        (bin_dir / tool).write_text(f"#!/bin/sh\n{body}\n")
        (bin_dir / tool).chmod(0o755)
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", **env}
    return subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", script], cwd=tmp_path, env=env, capture_output=True, text=True
    )


def _tag_check(tmp_path, event, tag, ref="refs/heads/master", exists=True):
    output = tmp_path / "output"
    output.write_text("")
    env = {
        "GITHUB_EVENT_NAME": event,
        "GITHUB_REF": ref,
        "GITHUB_REF_NAME": tag if event == "push" else ref.rsplit("/", 1)[1],
        "GITHUB_REPOSITORY": "Lupphes/BioDbCoRe",
        "GITHUB_OUTPUT": str(output),
        "INPUT_TAG": tag if event == "workflow_dispatch" else "",
    }
    result = _script("Check the tag", env, {"gh": f"exit {0 if exists else 1}"}, tmp_path)
    return result, output.read_text()


def test_the_tag_check_accepts_a_version_tag_from_both_triggers(tmp_path):
    for event in ("push", "workflow_dispatch"):
        (tmp_path / event).mkdir()
        result, output = _tag_check(tmp_path / event, event, "v1.0.0")
        assert result.returncode == 0, (event, result.stderr)
        assert output == "ref=refs/tags/v1.0.0\nversion=1.0.0\n", event


def test_the_tag_check_refuses_a_bad_or_missing_tag(tmp_path):
    cases = {
        "newline": ("workflow_dispatch", "v1.0.0\nv2.0.0", "refs/heads/master", True),
        "short": ("workflow_dispatch", "v1.0", "refs/heads/master", True),
        "no-v": ("workflow_dispatch", "1.0.0", "refs/heads/master", True),
        "shell": ("workflow_dispatch", "v1.0.0;touch x", "refs/heads/master", True),
        "candidate": ("push", "v1.0.0rc1", "refs/tags/v1.0.0rc1", True),
        "missing": ("workflow_dispatch", "v9.9.9", "refs/heads/master", False),
        "branch": ("workflow_dispatch", "v1.0.0", "refs/heads/feature", True),
    }
    for name, (event, tag, ref, exists) in cases.items():
        (tmp_path / name).mkdir()
        result, output = _tag_check(tmp_path / name, event, tag, ref, exists)
        assert result.returncode == 1, name
        assert output == "", name
    assert not (tmp_path / "shell" / "x").exists()


def test_the_token_check_needs_the_luppo_login(tmp_path):
    answers = {
        "ServerError: ('x', 503)": 1,
        "Anonymous User": 1,
        "Username: someone": 1,
        "Username: luppo-old": 1,
        "Using Anaconda API: https://api.anaconda.org\nUsername: luppo\nMember since: x": 0,
    }
    for number, (answer, status) in enumerate(answers.items()):
        (tmp_path / str(number)).mkdir()
        tools = {"anaconda": f"printf '%s\\n' '{answer}' >&2"}
        result = _script("Check the anaconda.org token", {"ANACONDA_API_TOKEN": "tok-5e3c"}, tools, tmp_path / str(number))
        assert result.returncode == status, answer
        if "503" in answer:
            assert "Could not check the anaconda.org token" in result.stderr and "503" in result.stderr
        elif status:
            assert "does not log in to anaconda.org as luppo" in result.stderr, answer
        assert "tok-5e3c" not in result.stdout + result.stderr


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
        for name in ("version", "build", "publish", "test", "tooluniverse"):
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
    tools = {"curl": "echo '{}' > package.json\nprintf 200", "jq": f"exit {jq_status}"}
    return _script("Refuse to overwrite a published version", {"VERSION": "9.9.9"}, tools, tmp_path)


def test_conda_stops_when_the_version_list_cannot_be_read(tmp_path):
    for status in (1, 2, 4, 5):
        (tmp_path / str(status)).mkdir()
        result = _version_check(tmp_path / str(status), status)
        assert result.returncode == 1, status
        assert "Could not read the version list" in result.stderr


def test_pypi_publishes_a_tag_after_the_tests_as_conda_does():
    text = (WORKFLOWS / "pypi-publish.yml").read_text()
    conda = (WORKFLOWS / "conda-publish.yml").read_text()
    trigger = on_block(text).split("  pull_request:", 1)[0]
    assert trigger.replace("such as v1.0.1", "such as v1.0.0") == on_block(conda).split("  pull_request:", 1)[0]
    assert "group: pypi-publish-${{ inputs.tag || github.ref_name }}" in text
    assert "cancel-in-progress: false" in text
    assert _block("Check the tag", "pypi-publish.yml") == _block("Check the tag")
    assert "if: github.event_name != 'pull_request'" in job(text, "version")
    assert "ref: ${{ needs.version.outputs.ref }}" in job(text, "test")
    assert "ref: ${{ needs.version.outputs.ref }}" in job(text, "build")
    publish = job(text, "publish")
    assert "needs: [version, test, build]" in publish
    assert "if: github.event_name == 'workflow_dispatch' || startsWith(github.ref, 'refs/tags/v')" in publish


def test_a_pull_request_builds_the_pypi_distributions_without_publishing():
    text = (WORKFLOWS / "pypi-publish.yml").read_text()
    paths = on_block(text).split("pull_request:\n", 1)[1]
    for path in ("setup.py", "pyproject.toml", "README.md", "LICENSE", ".github/workflows/pypi-publish.yml"):
        assert f'- "{path}"' in paths, path
    build = job(text, "build")
    assert "github.event_name == 'pull_request' && needs.version.result == 'skipped'" in build
    assert "run: python -m twine check --strict dist/*" in build
    assert "actions/upload-artifact@" in build and "if-no-files-found: error" in build


def test_only_the_pypi_publish_job_gets_the_oidc_token():
    text = (WORKFLOWS / "pypi-publish.yml").read_text()
    publish = job(text, "publish")
    assert text.count("id-token: write") == 1 and "permissions:\n      id-token: write" in publish
    assert "environment:\n      name: pypi\n" in publish
    assert "secrets." not in text and "password:" not in text and "user:" not in text
    assert publish.count("uses: ") == 2 and "run:" not in publish and "actions/checkout" not in publish
    assert "actions/download-artifact@" in publish and "pypa/gh-action-pypi-publish@" in publish
    assert "\npermissions:\n  contents: read\n" in text.split("\njobs:", 1)[0]


def test_pypi_refuses_a_published_version(tmp_path):
    answers = {
        "404": (0, ""),
        "200": (1, "never overwritten"),
        "503": (1, "Could not check"),
        "000": (1, "Could not check"),
    }
    for status, (code, message) in answers.items():
        (tmp_path / status).mkdir()
        tools = {"curl": f'echo "$*" > args\nprintf {status}'}
        step = "Refuse to overwrite a published version"
        result = _script(step, {"VERSION": "9.9.9"}, tools, tmp_path / status, "pypi-publish.yml")
        assert result.returncode == code, status
        assert message in result.stderr, status
        assert "https://pypi.org/pypi/biodbcore/9.9.9/json" in (tmp_path / status / "args").read_text()


def test_pypi_uploads_only_the_two_files_of_the_version(tmp_path):
    cases = {
        "good": (["biodbcore-9.9.9-py3-none-any.whl", "biodbcore-9.9.9.tar.gz"], 0),
        "other": (["biodbcore-9.9.8-py3-none-any.whl", "biodbcore-9.9.8.tar.gz"], 1),
        "extra": (["biodbcore-9.9.9-py3-none-any.whl", "biodbcore-9.9.9.tar.gz", "x.whl"], 1),
        "no-sdist": (["biodbcore-9.9.9-py3-none-any.whl"], 1),
    }
    for name, (files, code) in cases.items():
        (tmp_path / name / "dist").mkdir(parents=True)
        for file in files:
            (tmp_path / name / "dist" / file).write_text("")
        step = "Check that dist holds only this version"
        result = _script(step, {"VERSION": "9.9.9"}, {}, tmp_path / name, "pypi-publish.yml")
        assert result.returncode == code, (name, result.stderr)


def test_pypi_builds_only_the_tagged_version(tmp_path):
    for name, version, code in (("same", "9.9.9", 0), ("other", "9.9.8", 1), ("prefix", "9.9", 1)):
        (tmp_path / name / "src/biodbcore").mkdir(parents=True)
        (tmp_path / name / "src/biodbcore/__init__.py").write_text('__version__ = "9.9.9"\n')
        step = "Check the tag against the package version"
        result = _script(step, {"VERSION": version}, {}, tmp_path / name, "pypi-publish.yml")
        assert result.returncode == code, name
