# Spec Delta

## Purpose

Finds protein sequences in UniProt and protein structures in AlphaFold and RCSB PDB, by protein accession or by organism.

## ADDED Requirements

### Requirement: Protein sequence by accession
The protein source SHALL return the UniProt FASTA file for a UniProt accession.

#### Scenario: Yeast alcohol dehydrogenase
- **WHEN** the user fetches `uniprot:P00330`
- **THEN** the FASTA file holds one sequence of 348 residues

### Requirement: Reviewed proteins of an organism
The protein source SHALL return one item for the reviewed UniProt proteins of an organism, as one FASTA file.

#### Scenario: Yeast proteins
- **WHEN** the user finds `protein` for taxonomy id 559292
- **THEN** the item's file is a FASTA file of the reviewed proteins, with the count in the preview

#### Scenario: Organism without reviewed proteins
- **WHEN** the user finds `protein` for an organism that UniProt has no reviewed proteins for
- **THEN** the answer has no items and the note `UniProt lists no reviewed proteins for <organism>.`

### Requirement: Structures for a protein
The structure sources SHALL return the AlphaFold model and the RCSB PDB entries for a UniProt accession, and an RCSB entry for a PDB id.

#### Scenario: Structures of P00330
- **WHEN** the user finds `structure` for `P00330`
- **THEN** the answer holds `alphafold:AF-P00330-F1` and RCSB entries that include `rcsb:4W6Z`

#### Scenario: Structures by organism
- **WHEN** the user finds `structure` for an organism
- **THEN** the error says that structures are found by UniProt accession or PDB id

#### Scenario: PDB id
- **WHEN** the user fetches `rcsb:4W6Z`
- **THEN** the file `4W6Z.cif.gz` passes the gzip test

### Requirement: Files without source checksum are marked
Protein and structure files SHALL have the record value `checksum: none from source` and the size or gzip check that applies.

#### Scenario: AlphaFold record
- **WHEN** the user fetches `alphafold:AF-P00330-F1`
- **THEN** the record says that the source gives no checksum
- **AND** the output and the record name the gzip check, not md5

#### Scenario: Damaged file without source checksum
- **WHEN** a finished AlphaFold file changes on disk and the user fetches it again
- **THEN** the MD5 in the record shows the change and the file is downloaded again
