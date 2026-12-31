# Spec Delta

## Purpose

Exposes the find, fetch and BLAST functions of the core as MCP tools over stdio, so that an AI client can find and download biological data files.

## ADDED Requirements

### Requirement: Stdio server with a clean stdout
`biodbcore serve` SHALL start an MCP server over stdio and SHALL write only MCP protocol messages to stdout. Logs and progress SHALL go to stderr.

#### Scenario: Real stdio session
- **WHEN** a client sends `initialize`, `tools/list` and a `find_data` call over stdio
- **THEN** every stdout line parses as a JSON-RPC message

### Requirement: Tool set
The server SHALL list the tools `find_data`, `fetch_data` and `list_sources`, and `blast_local` from release 1.0.0. The kinds `genome`, `reads` and `variants` work from release 0.3.0, and `protein` and `structure` from 0.4.0, with the descriptions in `design.md`.

#### Scenario: Tool list
- **WHEN** a client calls `tools/list` on release 0.3.0
- **THEN** the answer holds exactly `find_data`, `fetch_data` and `list_sources`

### Requirement: Results hold metadata, never file content
Tool results SHALL hold items, paths, sizes, checks and hits. They SHALL NOT hold data file content, and SHALL cut text from a source to 200 characters.

#### Scenario: Fetch result
- **WHEN** `fetch_data` succeeds for `ena-variants:ERZ290008`
- **THEN** the result holds the file path and the record, and no VCF line

### Requirement: Writes stay in the data folder
The server SHALL write data files, records and BLAST databases only below the data folder (`BIODBCORE_DATA_DIR`), and SHALL refuse a path argument that leaves it. A folder link that the user made inside the data folder is part of the data folder: files written below it go where the link points, for example to a larger disk. No tool makes a link. A BLAST search also writes its query file and a link in a new folder in the system temporary folder, and removes them when it ends.

#### Scenario: Path escape
- **WHEN** a client calls `fetch_data` with the subfolder `../outside`
- **THEN** the call fails with "path outside the data folder" and nothing is written

### Requirement: BLAST reads only below the data folder
`blast_local` SHALL accept as database only a FASTA file below the data folder, as a path relative to it, or as an absolute path inside it, such as the path that `fetch_data` returns, and SHALL refuse a path that leaves it, also through a symbolic link.

#### Scenario: Database outside
- **WHEN** a client calls `blast_local` with the database `../etc/passwd`, `/etc/passwd`, or a symbolic link to a file outside the data folder
- **THEN** the call fails with "path outside the data folder" and BLAST+ does not run

#### Scenario: Path from fetch_data
- **WHEN** a client calls `blast_local` with the absolute path that `fetch_data` returned
- **THEN** the search runs and the result names the database relative to the data folder

### Requirement: BLAST query from a file
`blast_local` SHALL take the query as exactly one of `query`, a regular FASTA file with one sequence below the data folder (plain or gzip, with the path rules of `database`; a pipe or a folder is refused, while the CLI also reads a pipe), and `sequence`, letters that the user gave. The tool and argument descriptions SHALL tell the model to fetch a known accession and pass its path as `query`, and never to write a sequence from memory. The result SHALL name the query file relative to the data folder (or `sequence`), the first word of its FASTA header, and the number of letters.

#### Scenario: Query from fetch_data
- **WHEN** a client calls `fetch_data` for `uniprot:P00330` and then `blast_local` with the returned path as `query` and the reviewed yeast proteins as database
- **THEN** the best hit is `sp|P00330|ADH1_YEAST` with 100.0 % identity, and the result holds `query` `protein/P00330/P00330.fasta.gz`, `query_id` `sp|P00330|ADH1_YEAST` and `query_letters` 348

#### Scenario: Query file outside
- **WHEN** a client calls `blast_local` with the query `../etc/passwd`, `/etc/passwd`, or a symbolic link to a file outside the data folder
- **THEN** the call fails with "path outside the data folder" and BLAST+ does not run

#### Scenario: Both or no query
- **WHEN** a client calls `blast_local` with both `query` and `sequence`, or with neither
- **THEN** the call fails with "Give exactly one of query (a FASTA file below the data folder) and sequence."

### Requirement: Progress and resume for long downloads
`fetch_data` SHALL send progress notifications, and a repeat call after a client timeout SHALL resume the `.part` file of a file with an MD5 from the source. A file without one SHALL start again.

#### Scenario: Client gives up
- **WHEN** the client cancels a `fetch_data` call of a file with an MD5 from the source, and calls it again
- **THEN** the second call resumes from the size of the `.part` file

#### Scenario: Client gives up on a file without an MD5
- **WHEN** the client cancels a `fetch_data` call of a file without an MD5 from the source, and calls it again
- **THEN** the second call deletes the `.part` file and downloads the file from the first byte

### Requirement: Errors the model can read
Expected failures (nothing found, size limit, unknown organism, checksum mismatch) SHALL return a tool error with the CLI text, with each line from a source cut to 200 characters. Only the size limit text differs: it names the setting `BIODBCORE_MAX_BYTES`, not `--max_bytes`.

#### Scenario: Size limit
- **WHEN** `fetch_data` is called for an item above the size limit
- **THEN** the tool error shows the size and the limit, and says that only the user can raise it with `BIODBCORE_MAX_BYTES`
