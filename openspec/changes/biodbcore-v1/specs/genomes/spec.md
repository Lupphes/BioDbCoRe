# Spec Delta

## Purpose

Finds genome assemblies at NCBI for an organism or an accession and gives the genomic FASTA file with its NCBI checksum.

## ADDED Requirements

### Requirement: Reference genome first
The genome source SHALL return the assemblies that NCBI marks as reference genomes, marked `reference`, before any other assembly.

#### Scenario: One reference
- **WHEN** the user finds `genome` for taxonomy id 4932
- **THEN** the first item is `ncbi-genomes:GCF_000146045.2`, marked `reference`

#### Scenario: Strain id
- **WHEN** the user finds `genome` for taxonomy id 559292
- **THEN** the first item is `ncbi-genomes:GCF_000146045.2`

### Requirement: Other assemblies when no reference exists
When NCBI has no reference genome for the taxon, the genome source SHALL say so and list other assemblies, ordered by assembly level and then accession.

#### Scenario: No reference
- **WHEN** the taxon has assemblies but none is a reference
- **THEN** the answer says "no reference genome" and lists the other assemblies, none marked `reference`

### Requirement: Genomic FASTA with checksum
The item SHALL list the `<accession>_<name>_genomic.fna.gz` file from the NCBI genomes FTP folder, with the MD5 from that folder's `md5checksums.txt` and the size from the server. Before the first request to the folder, the genome source SHALL check that it is an https address of NCBI and that its name starts with `<accession>_`; otherwise it SHALL give a source error. A size request that is redirected SHALL stay a `HEAD` request. A positive `total_count` without reports SHALL be a source error.

#### Scenario: Folder of another accession
- **WHEN** NCBI Datasets gives the folder `other/` for `GCF_000146045.2`
- **THEN** the search fails with "not an NCBI folder of GCF_000146045.2" and sends no request to that folder

#### Scenario: Yeast file
- **WHEN** the user previews `ncbi-genomes:GCF_000146045.2`
- **THEN** the file is `GCF_000146045.2_R64_genomic.fna.gz` with MD5 `88c38b957b721dfc50e6c4df03b6242e`

### Requirement: Genome sizes as integers
The item SHALL hold the total and the ungapped genome length from NCBI as integers.

#### Scenario: Sizes in JSON
- **WHEN** the item is written as JSON
- **THEN** `genome_size` and `genome_size_ungapped` are JSON integers
