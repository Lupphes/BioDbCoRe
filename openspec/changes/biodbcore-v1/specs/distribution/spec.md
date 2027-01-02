# Spec Delta

## Purpose

Defines the licence, the supported Python versions, the packages and the release process that users of conda, Docker and pip depend on.

## ADDED Requirements

### Requirement: One licence everywhere
`LICENSE`, `setup.py` and `conda/meta.yaml` SHALL name the same licence. That licence is MIT, proposed until the owner confirms it (design D9).

#### Scenario: Licence check
- **WHEN** the test suite runs
- **THEN** a test compares the licence in the three files and passes

### Requirement: Supported Python versions
The package SHALL install and pass its tests on Python 3.11, 3.12, 3.13 and 3.14, and SHALL refuse to install on 3.10.

#### Scenario: Python matrix
- **WHEN** CI runs the tests on each supported version
- **THEN** all versions pass

### Requirement: Tests before publishing
Publishing to anaconda.org, PyPI and Docker Hub SHALL run only for a version tag `v*` and only after the tests pass.

#### Scenario: Push to master
- **WHEN** a commit is pushed to master without a tag
- **THEN** the tests run and nothing is published

#### Scenario: Publish an existing tag to conda again
- **WHEN** the owner starts the conda workflow from master with the input `tag` set to an existing tag `vX.Y.Z` whose version is not on anaconda.org
- **THEN** the workflow from master tests and builds the code of that tag and uploads it with the label `main`, and Docker publishes nothing

#### Scenario: Recipe change in a pull request
- **WHEN** a pull request changes `conda/` or the conda workflow
- **THEN** the package is built and its recipe tests run, without the anaconda.org token and without an upload

#### Scenario: Publish an existing tag to PyPI again
- **WHEN** the owner starts the PyPI workflow from master with the input `tag` set to an existing tag `vX.Y.Z` whose version is not on PyPI
- **THEN** the workflow from master tests and builds the code of that tag and uploads its sdist and wheel to PyPI, and Docker and conda publish nothing

#### Scenario: Packaging change in a pull request
- **WHEN** a pull request changes `setup.py`, `pyproject.toml`, `README.md`, `LICENSE` or the PyPI workflow
- **THEN** the sdist and the wheel are built and pass `twine check --strict`, without an OIDC token and without an upload

### Requirement: PyPI trusted publishing
The PyPI upload SHALL use PyPI trusted publishing from the workflow file `pypi-publish.yml` and the GitHub environment `pypi`, with no token or password. Only the upload job SHALL get the permission `id-token: write`. The upload job SHALL only download and upload the files that a job without that permission built. The workflow SHALL stop before the upload when the tag is not the package version, or when the version is already on PyPI.

#### Scenario: Tag and package version differ
- **WHEN** the tag is `v1.0.2` and `__version__` is `1.0.1`
- **THEN** the build job fails and nothing is uploaded

#### Scenario: Version already on PyPI
- **WHEN** `https://pypi.org/pypi/biodbcore/<version>/json` answers HTTP 200, or an answer other than 404
- **THEN** the workflow stops before the build and nothing is uploaded

### Requirement: PyPI project page
The sdist and the wheel SHALL carry the README as a Markdown long description, the file `LICENSE` and the licence expression `MIT`. Links in the README SHALL work on PyPI, so they are absolute.

#### Scenario: Distribution check
- **WHEN** the sdist and the wheel are built
- **THEN** `twine check --strict` passes, and the sdist holds `LICENSE` and `README.md`

### Requirement: Docker image runs biodbcore
The Docker image SHALL have the ENTRYPOINT `biodbcore` and SHALL include BLAST+ from release 1.0.0.

#### Scenario: Help in Docker
- **WHEN** a user runs `docker run --rm luppo/biodbcore:1.0.0 --help`
- **THEN** the help lists `find`, `fetch` and `sources`

#### Scenario: BLAST+ in Docker
- **WHEN** a user runs `docker run --rm --entrypoint blastp luppo/biodbcore:1.0.0 -version`
- **THEN** it prints the BLAST+ version

### Requirement: Old releases stay published
Publishing SHALL NOT delete or overwrite an existing Docker tag other than `latest`, an existing conda version or an existing PyPI version.

#### Scenario: Pinned old image
- **WHEN** 1.0.0 is published
- **THEN** `luppo/biodbcore:1b8dd90e307a6937b09b9d7088f3b8ec5e8dacc8` and conda `luppo::biodbcore=0.1.3` still resolve

### Requirement: No personal data in the tool
The code and packages SHALL hold no default email address or user name that the tool sends to a source.

#### Scenario: Code search
- **WHEN** a test searches the package source for email addresses
- **THEN** it finds none outside package metadata
