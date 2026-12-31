# Spec Delta

## Purpose

Lets a separate Python package add a data source or a tool to BioDbCoRe without a change to BioDbCoRe itself.

## ADDED Requirements

### Requirement: Sources and tools load from entry points
The system SHALL load sources from the entry point group `biodbcore.sources` and tools from `biodbcore.tools`. The built-in sources and tools SHALL use the same groups.

#### Scenario: Test plugin
- **WHEN** a test package registers a source for the kind `genome`
- **THEN** `biodbcore sources` lists it and `find` asks it

#### Scenario: Plugin not installed
- **WHEN** the test package is not installed
- **THEN** `biodbcore sources` does not list it

### Requirement: A broken plugin does not stop the tool
A plugin that fails to load SHALL give one warning on stderr that names it, and the other sources and tools SHALL still work.

#### Scenario: Import error
- **WHEN** a plugin raises an error on import
- **THEN** stderr names the plugin and `find` answers from the other sources

### Requirement: Answers of a plugin source are checked
Each item of a plugin source SHALL have an accession that the source accepts, safe single file names that do not end like a companion file (`.part`, `.lock`, `.biodbcore.json`, `.biodbcore.json.tmp`) and file sizes of 0 or more bytes; otherwise its whole answer SHALL give a source error that names it. An answer that BioDbCoRe cannot read, such as a file entry that is not a file, a total that is not a count of 0 or more, or notes that are not a list of texts, SHALL give the same source error, so that the other sources still answer. A plugin source that sets `hosts` (domain names, or origins such as `http://127.0.0.1:8000`) SHALL also have its file addresses checked as for a built-in source. A plugin source without `hosts` keeps the addresses it gives. A redirect from a plugin address SHALL stay on the origin (scheme, host and port) of the first address, or go to an `https` address of a built-in source; the `hosts` of a plugin source do not add to the redirect targets. A source that checked only the first part of its list MAY give that count as `checked` in its answer; a `checked` that is not a count from 0 to the total SHALL give the same source error.

#### Scenario: Unsafe file name
- **WHEN** a plugin source gives the file name `..`
- **THEN** `find` warns `<source> failed:` and the name is not used

### Requirement: Core importable without CLI or MCP
The core functions SHALL be importable and callable from Python without starting the CLI or the MCP server, so that the ToolUniverse plugin can call them.

#### Scenario: Python call
- **WHEN** a script imports the core and calls find for `ERZ290008`
- **THEN** it gets the item, and nothing is written to stdout
