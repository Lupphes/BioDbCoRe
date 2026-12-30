# Spec Delta

## Purpose

Runs BLAST+ on the user's machine for one query sequence against a FASTA file, so that sequence search works without an online service.

## ADDED Requirements

### Requirement: BLAST against a FASTA file
The BLAST tool SHALL build a BLAST database from a FASTA file, choose `blastp` or `blastn` from the sequence type, and return the top hits with subject id, identity, alignment length, e-value and positions.

#### Scenario: Protein hit
- **WHEN** the user runs BLAST for residues 51 to 200 of P00330 against a FASTA file of reviewed yeast proteins
- **THEN** the first hit is P00330

#### Scenario: DNA hit
- **WHEN** the user runs BLAST for 600 bases of a yeast chromosome against the yeast genome
- **THEN** the first hit is that chromosome at the same positions

### Requirement: No hit is an answer
A search without a hit below the e-value limit SHALL return zero hits and no error.

#### Scenario: Shuffled sequence
- **WHEN** the user runs BLAST for a shuffled protein sequence
- **THEN** the answer has zero hits and the CLI exits 0

### Requirement: Database reuse
The BLAST tool SHALL reuse a database when the FASTA file has the same size and modification time, and SHALL build it again otherwise.

#### Scenario: Second search
- **WHEN** the user runs two searches against the same unchanged FASTA file
- **THEN** the second search does not run `makeblastdb`

### Requirement: Missing BLAST+
When BLAST+ is not on `PATH`, the tool SHALL fail with a message that gives the install command.

#### Scenario: Not installed
- **WHEN** `blastp` is not on `PATH`
- **THEN** the message is `BLAST+ is not installed. Install it with: conda install -c bioconda blast`
