# Spec Delta

## Purpose

Finds sequencing runs at ENA for an organism or a run accession, ranks them in a fixed order, and gives their FASTQ files over https with ENA's checksums.

## ADDED Requirements

### Requirement: Ranked search over all matching runs
The reads source SHALL rank all runs that match the filters, by library strategy, platform, base count (largest first) and run accession, and SHALL return the same ranking for the same ENA data.

#### Scenario: Stable best run
- **WHEN** the same reads search runs three times
- **THEN** the first item is the same run each time

#### Scenario: Too many runs
- **WHEN** more than 500,000 runs match
- **THEN** the search stops before it downloads the run list and asks for filters

### Requirement: Valid ENA filter names
The reads source SHALL accept only the `instrument_platform` and `library_strategy` values in ENA's controlled vocabulary, case-insensitive, and SHALL map the short names `pacbio`, `nanopore`, `iontorrent`, `454` and `solid`.

#### Scenario: Short platform name
- **WHEN** the user filters on `pacbio`
- **THEN** the ENA query uses `PACBIO_SMRT`

#### Scenario: Model name
- **WHEN** the user filters on `hiseq`
- **THEN** the search fails before any request to ENA with the list of valid platform names

### Requirement: Coverage filter needs a genome size
A coverage filter SHALL be sent to ENA as a base count range, computed in decimal arithmetic so that an exact boundary stays inside the range, and SHALL fail with a clear error when no genome size is known.

#### Scenario: Decimal coverage
- **WHEN** the user sets a minimum and a maximum coverage of 1.1 and a genome size of 100
- **THEN** the query holds `base_count>=110 AND base_count<=110`

#### Scenario: Coverage with size
- **WHEN** the user sets a minimum coverage of 40 and a genome size of 12,071,326
- **THEN** the query holds `base_count>=482853040`

### Requirement: FASTQ files over https with checksums
Each run item SHALL list its FASTQ files as https URLs with `fastq_bytes` and `fastq_md5` from ENA. A run without FASTQ files SHALL be left out with a note, and SHALL NOT take a place in the result: the source SHALL go on down the ranked list, 50 runs per request, until it has `max_results` runs with files, the list ends, or it has checked 1,000 runs, and SHALL then say how many runs it checked. When more than 10 runs are left out for this reason, one note SHALL give their count. When more than 10 runs are left out because ENA gave no usable details for them, the first 10 notes SHALL be followed by one note with the count of the rest.

#### Scenario: Best run without files
- **WHEN** the best ranked run has no FASTQ files and `max_results` is 1
- **THEN** the result holds the next run with files, and a note names the run that is left out

#### Scenario: Run files
- **WHEN** the user previews `ena-reads:DRR001833`
- **THEN** both files have https URLs, sizes and MD5 values

### Requirement: Subtaxa on request
The reads source SHALL search the exact taxon by default and SHALL include subtaxa when the user asks.

#### Scenario: Include strains
- **WHEN** the user searches yeast reads with `--include_subtaxa`
- **THEN** the ENA query uses `tax_tree(4932)`
