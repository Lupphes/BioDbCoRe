# Spec Delta

## Purpose

Finds VCF files for any organism in ENA analyses, including the files of EVA studies, and gives them with ENA's sizes and checksums.

## ADDED Requirements

### Requirement: VCF search by organism
The variants source SHALL search ENA analyses of type `SEQUENCE_VARIATION` under the taxon and its subtaxa, and SHALL list each VCF or BCF file with its index file when ENA has one.

#### Scenario: Yeast VCF
- **WHEN** the user finds `variants` for taxonomy id 4932
- **THEN** the answer holds VCF items from ENA analyses of *Saccharomyces cerevisiae*

#### Scenario: Too many analyses
- **WHEN** more than 100,000 analyses match a taxon or a study accession
- **THEN** the search stops before it reads the rows and asks for a narrower taxon, exit 2

#### Scenario: No VCF
- **WHEN** the user finds `variants` for taxonomy id 562
- **THEN** the answer has zero items, no error, and the CLI prints `No variants found for Escherichia coli (562) in ena-variants.`

### Requirement: VCF by analysis or study accession
The variants source SHALL accept an ERZ analysis accession and a PRJEB study accession. For an ERZ accession, a row with file data that BioDbCoRe cannot read SHALL be a source error (exit 1), not "nothing found"; for a study or a taxon, such a row SHALL be left out with a note. A row of ENA with another number of cells than the header SHALL be a source error; ENA keeps empty last cells, so a file without an MD5 from ENA stays allowed and is marked as not checked. A size from ENA that is not empty and not a whole number SHALL be a source error; an empty size stays allowed.

#### Scenario: Unreadable analysis row
- **WHEN** ENA lists ERZ290008 with two files, two sizes and three MD5 values
- **THEN** `biodbcore fetch ena-variants:ERZ290008` fails with exit 1 and the message names the counts

#### Scenario: Study accession
- **WHEN** the user finds `PRJEB13488`
- **THEN** the answer lists the VCF analyses of that study

### Requirement: VCF files with checksums
Each VCF file SHALL have an https URL, `submitted_bytes` and `submitted_md5` from ENA.

#### Scenario: Control file
- **WHEN** the user fetches `ena-variants:ERZ290008`
- **THEN** `WA_RM_2_T4.de_novo.vcf.gz` has 3,539 bytes and its MD5 matches ENA
