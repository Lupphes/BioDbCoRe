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

### Requirement: Core importable without CLI or MCP
The core functions SHALL be importable and callable from Python without starting the CLI or the MCP server, so that the ToolUniverse plugin can call them.

#### Scenario: Python call
- **WHEN** a script imports the core and calls find for `ERZ290008`
- **THEN** it gets the item, and nothing is written to stdout
