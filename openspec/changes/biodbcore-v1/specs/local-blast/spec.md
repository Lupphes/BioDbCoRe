# Spec Delta

## Purpose

Runs BLAST+ on the user's machine for one query sequence against a FASTA file, so that sequence search works without an online service.

## ADDED Requirements

### Requirement: BLAST against a FASTA file
The BLAST tool SHALL build a BLAST database from a FASTA file, choose the program from the sequence types of the query and the database (`blastp` for protein against protein, `blastn` for DNA against DNA, `tblastn` for protein against DNA, `blastx` for DNA against protein), and return the top hits, one per aligned region, with subject id, identity, alignment length, e-value, positions and, for a DNA database, the strand. A sequence is DNA when at least 90 % of its letters are `A`, `C`, `G`, `T`, `U` or `N`.

#### Scenario: Protein hit
- **WHEN** the user runs BLAST for residues 51 to 200 of P00330 against a FASTA file of reviewed yeast proteins
- **THEN** the first hit is P00330

#### Scenario: DNA hit
- **WHEN** the user runs BLAST for 600 bases of a yeast chromosome against the yeast genome
- **THEN** the first hit is that chromosome at the same positions, on the plus strand

#### Scenario: DNA hit on the minus strand
- **WHEN** the user runs BLAST for the reverse complement of those 600 bases
- **THEN** the first hit is that chromosome at the same positions, end first, on the minus strand

#### Scenario: Short DNA query
- **WHEN** the user runs BLAST for 24 bases of a chromosome
- **THEN** the first hit is that chromosome at the same positions

#### Scenario: Copies on one sequence
- **WHEN** a chromosome holds three copies of the query
- **THEN** each copy is a hit

#### Scenario: Space in the path
- **WHEN** the FASTA file is in a folder whose name has a space
- **THEN** the search builds the database and gives the hit

#### Scenario: Protein against a genome
- **WHEN** the user runs BLAST for P00330 against the yeast genome
- **THEN** the program is `tblastn` and the first hit is the ADH1 locus on chromosome XV

#### Scenario: DNA against proteins
- **WHEN** the user runs BLAST for 600 bases of a coding region against the reviewed yeast proteins
- **THEN** the program is `blastx` and the first hit is the protein of that region

### Requirement: Bounded query and result
The BLAST tool SHALL accept one query sequence of at most 100,000 letters, with sequence letters only, as letters or as a FASTA file (plain or gzip, at most 1 MB), and SHALL return at most `max_hits` hits (1 to 100, default 10) with titles cut to 200 characters. The arguments SHALL go to BLAST+ as separate arguments, never through a shell.

#### Scenario: Long query
- **WHEN** the query has 100,001 letters
- **THEN** the search is refused with "The query has 100,001 letters. The most is 100,000." and BLAST+ does not run

#### Scenario: Option in the query
- **WHEN** the query is `MSIPET -out /tmp/x`
- **THEN** the search is refused because the query holds a letter that is not a sequence letter

#### Scenario: Unreadable FASTA file
- **WHEN** the FASTA file is a broken gzip file, or breaks after its first 100,000 letters
- **THEN** the search fails with "Cannot read <file>:" and the reason, exit 1, and leaves no new database

#### Scenario: Too many hits asked
- **WHEN** `max_hits` is 1000
- **THEN** the search is refused with "max_hits must be a whole number from 1 to 100."

#### Scenario: Huge e-value
- **WHEN** `evalue` is 1001
- **THEN** the search is refused with "evalue must be a number above 0 and at most 1000, for example 1e-5."

### Requirement: BLAST+ sends nothing and stops in time
Every BLAST+ process SHALL run with `BLAST_USAGE_REPORT=false`. For an AI client, each BLAST+ process SHALL stop after `BIODBCORE_BLAST_TIMEOUT` seconds (default 600, at most 604,800), and the error SHALL name the setting. Any other value of the setting SHALL give a usage error.

#### Scenario: Slow search for an AI client
- **WHEN** `blastp` runs longer than the time limit
- **THEN** it is stopped and the tool gives "blastp stopped after <n> seconds. The user can raise the time limit with the setting BIODBCORE_BLAST_TIMEOUT."

### Requirement: No hit is an answer
A search without a hit below the e-value limit SHALL return zero hits and no error.

#### Scenario: Shuffled sequence
- **WHEN** the user runs BLAST for a shuffled protein sequence
- **THEN** the answer has zero hits and the CLI exits 0

### Requirement: Database reuse
The BLAST tool SHALL reuse a database when the FASTA file has the same size and modification time, and SHALL build it again otherwise. It SHALL read the sequence type of the FASTA file inside the database lock, together with the stamp. A finished database SHALL hold only the stamp and the `db.*` files of BLAST+; the building mark SHALL be removed after the database moves into place, and a database folder that still holds the mark SHALL count as made by BioDbCoRe. Before a rebuild starts, and again directly before it removes `<file>.blastdb`, the tool SHALL refuse when that folder holds anything else, apart from a `.DS_Store` file that macOS Finder makes.

#### Scenario: Second search
- **WHEN** the user runs two searches against the same unchanged FASTA file
- **THEN** the second search does not run `makeblastdb`

#### Scenario: Changed FASTA
- **WHEN** the FASTA file gets a new modification time
- **THEN** the next search runs `makeblastdb` again

#### Scenario: Stopped build
- **WHEN** a search is killed while `makeblastdb` runs
- **THEN** no new `<file>.blastdb` folder is trusted, and the next search deletes the `<file>.blastdb.building-*` folder and builds again

#### Scenario: Folder that BioDbCoRe did not make
- **WHEN** `<file>.blastdb` exists without a stamp file, or is a link
- **THEN** the search fails with a message to move or remove it, and the folder is not changed

#### Scenario: Other files in the database folder
- **WHEN** `<file>.blastdb` holds a file that BioDbCoRe did not make and the FASTA file changed
- **THEN** the search fails with "holds files that BioDbCoRe did not make", and the folder is not changed

#### Scenario: Two searches at once
- **WHEN** two searches against the same new FASTA file start at the same time
- **THEN** one search builds the database, the other waits and uses it, and both give the hit

### Requirement: Missing BLAST+
When BLAST+ is not on `PATH`, the tool SHALL fail with a message that gives the install command.

#### Scenario: Not installed
- **WHEN** `blastp` is not on `PATH`
- **THEN** the message is `BLAST+ is not installed. Install it with: conda install -c bioconda blast`, the CLI exits 2, and `find`, `fetch` and `sources` still work
