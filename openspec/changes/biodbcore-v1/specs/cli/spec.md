# Spec Delta

## Purpose

Defines the `biodbcore` commands, what they write to stdout and stderr, and their exit codes, so that people and scripts can rely on them.

## ADDED Requirements

### Requirement: Commands
The CLI SHALL offer `find`, `fetch` and `sources` from release 0.2.0, `serve` from 0.3.0 and `blast` from 1.0.0, and no other command.

#### Scenario: Help
- **WHEN** the user runs `biodbcore --help` on release 0.2.0
- **THEN** the help lists `find`, `fetch` and `sources`, and no `--mode` option

### Requirement: Result on stdout, messages on stderr
Each command SHALL write only its result to stdout, as text or as JSON with `--json`. Messages, warnings and progress SHALL go to stderr.

#### Scenario: JSON result
- **WHEN** the user runs `biodbcore find --kind genome --taxonomy_id 4932 --json`
- **THEN** stdout parses as one JSON document and stderr holds any messages

### Requirement: Exit codes
Each command SHALL exit 0 on success and when nothing is found, 1 when a download or a check fails, and 2 for invalid input or a refused request.

#### Scenario: Nothing found
- **WHEN** a find has zero items
- **THEN** the command exits 0

#### Scenario: Checksum failure
- **WHEN** a fetched file fails its MD5 check
- **THEN** the command exits 1

#### Scenario: Size limit
- **WHEN** a fetch is refused because the known size of a file is above the size limit
- **THEN** the command exits 2

#### Scenario: Size limit during download
- **WHEN** a file of unknown size passes the size limit during download
- **THEN** the partial file is deleted and the command exits 1
