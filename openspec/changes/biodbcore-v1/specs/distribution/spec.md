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
Publishing to anaconda.org and Docker Hub SHALL run only for a version tag `v*` and only after the tests pass.

#### Scenario: Push to master
- **WHEN** a commit is pushed to master without a tag
- **THEN** the tests run and nothing is published

#### Scenario: Publish an existing tag to conda again
- **WHEN** the owner starts the conda workflow from master with the input `tag` set to an existing tag `vX.Y.Z` whose version is not on anaconda.org
- **THEN** the workflow from master tests and builds the code of that tag and uploads it with the label `main`, and Docker publishes nothing

#### Scenario: Recipe change in a pull request
- **WHEN** a pull request changes `conda/` or the conda workflow
- **THEN** the package is built and its recipe tests run, without the anaconda.org token and without an upload

### Requirement: Docker image runs biodbcore
The Docker image SHALL have the ENTRYPOINT `biodbcore` and SHALL include BLAST+ from release 1.0.0.

#### Scenario: Help in Docker
- **WHEN** a user runs `docker run --rm luppo/biodbcore:1.0.0 --help`
- **THEN** the help lists `find`, `fetch` and `sources`

#### Scenario: BLAST+ in Docker
- **WHEN** a user runs `docker run --rm --entrypoint blastp luppo/biodbcore:1.0.0 -version`
- **THEN** it prints the BLAST+ version

### Requirement: Old releases stay published
Publishing SHALL NOT delete or overwrite an existing Docker tag other than `latest`, or an existing conda version.

#### Scenario: Pinned old image
- **WHEN** 1.0.0 is published
- **THEN** `luppo/biodbcore:1b8dd90e307a6937b09b9d7088f3b8ec5e8dacc8` and conda `luppo::biodbcore=0.1.3` still resolve

### Requirement: No personal data in the tool
The code and packages SHALL hold no default email address or user name that the tool sends to a source.

#### Scenario: Code search
- **WHEN** a test searches the package source for email addresses
- **THEN** it finds none outside package metadata
