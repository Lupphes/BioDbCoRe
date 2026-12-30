# Spec Delta

## Purpose

Keeps today's `biodbcore --mode refseq|ena|both` command working through all 1.x releases, with its bugs repaired, so that existing scripts do not break.

## ADDED Requirements

### Requirement: Legacy modes download the right data
The legacy command SHALL download the NCBI reference genome in `refseq` mode, the ranked ENA runs in `ena` mode, and both in `both` mode, with the options of version 0.1.3 except `--assembly_quality`.

#### Scenario: Reference genome for yeast
- **WHEN** the user runs `biodbcore --mode refseq --taxonomy_id 4932 --outdir data`
- **THEN** `data/GCF_000146045.2_R64_genomic.fna.gz` exists and its MD5 equals the value in NCBI's `md5checksums.txt`

#### Scenario: Reference genome where the first summary row was wrong
- **WHEN** the user runs `refseq` mode for taxonomy id 573
- **THEN** the downloaded genome is GCF_000240185.1

#### Scenario: Several reference genomes
- **WHEN** NCBI marks more than one reference genome for the taxonomy id
- **THEN** the command takes the lowest accession and names the others on stderr

#### Scenario: No reference genome
- **WHEN** NCBI has no reference genome for the taxonomy id
- **THEN** the command exits 1 with a message that says so

### Requirement: Legacy result files keep their names and keys
The legacy command SHALL write `<mode>_results.json` in the output folder for each of the three modes, with the keys of version 0.1.3, sizes as integers, and a `failed` list.

#### Scenario: Both mode writes its result file
- **WHEN** `--mode both` finishes
- **THEN** `both_results.json` exists and holds the genome keys and the reads keys

#### Scenario: Only files of this run are listed
- **WHEN** the output folder holds files from an earlier run
- **THEN** `all_files_flat` lists only the files that this run downloaded or checked

### Requirement: Legacy exit codes show failure
The legacy command SHALL exit 0 on success and when nothing is found, 1 when a download fails, and 2 for an invalid option.

#### Scenario: Failed download
- **WHEN** one FASTQ file fails its checksum
- **THEN** the command exits 1 and the result file lists the file under `failed`

#### Scenario: Removed option
- **WHEN** the user passes `--assembly_quality`
- **THEN** the command exits 2 and says that the option is removed because ENA does not support it

#### Scenario: Coverage filter without a genome size
- **WHEN** the user passes `--minimum_coverage` in `ena` mode without `--genome_size_ungapped` or `--reference_genome`
- **THEN** the command exits 2 and names `--genome_size_ungapped`

### Requirement: Legacy mode shows the total size first
The legacy command SHALL print the total size of the files it will download on stderr before the first byte.

#### Scenario: Size shown
- **WHEN** `ena` mode selects a run
- **THEN** stderr shows the run accession and its total size before the download starts

### Requirement: Legacy mode is marked deprecated
From release 0.3.0, the legacy command SHALL print one deprecation line on stderr that names `biodbcore fetch` and version 2.0.

#### Scenario: Deprecation line
- **WHEN** the user runs any `--mode` command on 0.3.0 or later
- **THEN** stderr starts with the deprecation line and stdout does not contain it

### Requirement: Pipeline import keeps working
`from biodbcore import Pipeline` SHALL keep its constructor arguments and `run()` through 1.x and run the repaired code.

#### Scenario: Old Python caller
- **WHEN** a script calls `Pipeline(taxonomy_id=4932, outdir="data", mode="refseq").run()`
- **THEN** it returns a dict with `reference_genome`, `genome_size` and `genome_size_ungapped`
