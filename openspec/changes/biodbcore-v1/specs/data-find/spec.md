# Spec Delta

## Purpose

Finds data items of one kind for an organism or an accession, and shows source, size, format and checksum before anything is downloaded.

## ADDED Requirements

### Requirement: Find by organism
The system SHALL accept a kind and either an organism name or a taxonomy id, and return the matching items from every installed source of that kind.

#### Scenario: Name resolves to one taxon
- **WHEN** the user finds `genome` for the organism name "Saccharomyces cerevisiae"
- **THEN** the search uses taxonomy id 4932 and the answer names that id

#### Scenario: Name matches several taxa
- **WHEN** an organism name matches more than one taxon
- **THEN** the answer lists the candidate taxa with their ids and returns no items

#### Scenario: Unknown organism
- **WHEN** no taxon matches the name or the id
- **THEN** the answer is an "unknown organism" error

### Requirement: Find by accession
The system SHALL select the sources from the accession pattern, ask every source that accepts it, and return their items. A kind, when given, SHALL keep only the sources of that kind.

#### Scenario: Known accession
- **WHEN** the user finds `ERZ290008`
- **THEN** the answer is the item `ena-variants:ERZ290008` with its VCF file

#### Scenario: Accession accepted by several sources
- **WHEN** the user finds `P00330`
- **THEN** the answer holds `uniprot:P00330`, `alphafold:AF-P00330-F1` and the `rcsb` entries, and names the three sources as searched

#### Scenario: Kind that the accession does not have
- **WHEN** the user finds `4W6Z` with the kind `protein`
- **THEN** the answer is the error `4W6Z is structure data, not protein.`

#### Scenario: Unknown accession pattern
- **WHEN** no installed source accepts the accession pattern
- **THEN** the answer is an "unknown accession" error

### Requirement: Preview without download
Each item in an answer SHALL list its files with URL, size when the source gives it, format, and whether a checksum exists. Find SHALL download no data file.

#### Scenario: Preview of a VCF item
- **WHEN** the user finds `ERZ290008`
- **THEN** the file shows 3,539 bytes, format `vcf.gz` and checksum `md5`, and no file is written

### Requirement: Nothing found is an answer
When no source has an item, the system SHALL return zero items with a message that names the kind, the organism and the sources searched, and SHALL NOT report an error. When the total is above zero but no item can be fetched, the message SHALL say so, next to the notes of the sources. When a source checked only part of its list, the message SHALL speak only of the checked part, for example "None of the first 1,000 of 1,001 reads found ... can be fetched."

#### Scenario: No runs for an organism
- **WHEN** the user finds `reads` for a taxon that has no ENA runs
- **THEN** the answer has zero items, the CLI exits 0 and prints `No reads found for <organism> (<taxonomy id>) in ena-reads.`

### Requirement: One failing source does not hide the others
When one source fails, the answer SHALL hold the items of the other sources and a warning that names the failed source. When every source of the kind fails, the search SHALL fail with each warning, and not report "nothing found".

#### Scenario: Source timeout
- **WHEN** one of two sources of a kind times out after its retries
- **THEN** the answer holds the other source's items and a warning that names the failed source

#### Scenario: Every source fails
- **WHEN** the only source of a kind answers HTTP 400
- **THEN** the CLI prints `<source> failed: <error>` on stderr and exits 1

### Requirement: Results are limited and deterministic
The system SHALL return at most `max_results` items (default 10; at most 100 for an AI client) with the total count, in the same order for the same remote data.

#### Scenario: Same query twice
- **WHEN** the same find runs twice without a change in the remote data
- **THEN** both answers list the same items in the same order
