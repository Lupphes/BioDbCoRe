# Spec Delta

## Purpose

Gives the find, fetch and source list functions of the core to ToolUniverse users as ToolUniverse tools, through an optional extra of the biodbcore package and without a change to ToolUniverse.

## ADDED Requirements

### Requirement: Plugin entry point
The package SHALL declare the entry point `biodbcore` in the group `tooluniverse.plugins` with the value `biodbcore.tooluniverse`. That package SHALL hold the tool classes and `data/biodbcore_tools.json`, and no other module.

#### Scenario: Tools load
- **WHEN** ToolUniverse 1.6.4 loads its tools with `biodbcore[tooluniverse]` installed
- **THEN** the tool list holds `BioDbCoRe_find_data`, `BioDbCoRe_fetch_data`, `BioDbCoRe_blast_local` and `BioDbCoRe_list_sources`

### Requirement: Same core as the CLI and MCP
The ToolUniverse tools SHALL call the same core functions as the MCP tools, with the same descriptions and arguments, and SHALL return the same items.

#### Scenario: Same item
- **WHEN** `BioDbCoRe_find_data` runs for `GCF_000146045.2`
- **THEN** its data holds the same item as `biodbcore find --accession GCF_000146045.2 --json`

### Requirement: Results and errors
A tool SHALL return `{"status": "success", "data": ...}` with metadata and paths only, never file content, and text from a source cut to 200 characters. An expected failure SHALL return `{"error": ...}` with the CLI text, or for the size limit with the text of the MCP tool, and SHALL NOT raise. Writes SHALL stay below the data folder, except the temporary query file of a BLAST search, which goes in the system temporary folder.

#### Scenario: Size limit
- **WHEN** `BioDbCoRe_fetch_data` is called for an item whose known size is above the size limit
- **THEN** the result is `{"error": ...}` with the size, the limit and the sentence that only the user can raise it with `BIODBCORE_MAX_BYTES`, and nothing is downloaded

#### Scenario: Size limit during download
- **WHEN** a file of unknown size passes the size limit during `BioDbCoRe_fetch_data`
- **THEN** the result is `{"error": ...}` with the limit and the same sentence, and the partial file is deleted

#### Scenario: Path escape
- **WHEN** `BioDbCoRe_fetch_data` is called with the subfolder `../outside`
- **THEN** the result is `{"error": ...}` with "path outside the data folder" and nothing is written

#### Scenario: Link that the user made
- **WHEN** the user made `variants` in the data folder a link to a folder on another disk, and `BioDbCoRe_fetch_data` fetches `ena-variants:ERZ290008`
- **THEN** the files are written through the link, as for the MCP tool; no tool makes a link

#### Scenario: BLAST database outside
- **WHEN** `BioDbCoRe_blast_local` is called with the database `../etc/passwd`
- **THEN** the result is `{"error": ...}` with "path outside the data folder" and BLAST+ does not run

#### Scenario: BLAST query from a file
- **WHEN** `BioDbCoRe_blast_local` is called with the query `protein/P00330/P00330.fasta.gz` that `BioDbCoRe_fetch_data` downloaded, against the reviewed yeast proteins
- **THEN** the best hit is `sp|P00330|ADH1_YEAST` with 100.0 % identity, and the data names the query file and `query_id` `sp|P00330|ADH1_YEAST`

#### Scenario: BLAST query file outside
- **WHEN** `BioDbCoRe_blast_local` is called with the query `/etc/passwd`
- **THEN** the result is `{"error": ...}` with "path outside the data folder" and BLAST+ does not run

### Requirement: Works without ToolUniverse
The package SHALL list `tooluniverse` only in the extra `tooluniverse`, and SHALL import it only in `biodbcore.tooluniverse`.

#### Scenario: Install without the extra
- **WHEN** biodbcore is installed without the extra and the tests run
- **THEN** all tests other than the ToolUniverse tests pass, and `import biodbcore` does not load `tooluniverse`
