# Spec Delta

## Purpose

Defines the licence, the supported Python versions, the packages and the release process that users of conda, Docker and pip depend on.

## ADDED Requirements

### Requirement: One licence everywhere
`LICENSE`, `setup.py` and `conda/meta.yaml` SHALL name the same licence, which the owner chooses.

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

### Requirement: Docker image keeps today's call
The Docker image SHALL have no ENTRYPOINT, so that `docker run luppo/biodbcore biodbcore ...` works as today, and SHALL include BLAST+ from release 1.0.0.

#### Scenario: Legacy call in Docker
- **WHEN** a user runs `docker run --rm luppo/biodbcore:0.2.0 biodbcore --help`
- **THEN** the help text shows the legacy options

### Requirement: No personal data in the tool
The code and packages SHALL hold no default email address or user name that the tool sends to a source.

#### Scenario: Code search
- **WHEN** a test searches the package source for email addresses
- **THEN** it finds none outside package metadata
