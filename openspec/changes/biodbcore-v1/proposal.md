# Proposal

## Why

BioDbCoRe 0.1.3 downloads a RefSeq genome and ENA reads for one taxonomy id. Today the genome download fails for every species with HTTP 404, and other bugs give wrong or broken files without an error. The owner wants a small standalone tool that finds and downloads biological data files for any organism, runs local BLAST+, and works over the command line and MCP. A ToolUniverse plugin comes later, so the core must stay importable.

The tested facts behind this proposal are in `design.md`, section Context.

## What Changes

Version 1 has five milestones. Each milestone is one release and works alone. The repairs come first.

1. **Repair today's tool** (release 0.2.0)
   - Genome download works again and picks the reference genome (NCBI Datasets search, NCBI genomes FTP file).
   - A file is complete only after its size and checksum are correct. A partial file is resumed or replaced.
   - Reads download over https. ENA platform and strategy names are validated. `--assembly_quality` is removed, because ENA rejects it with HTTP 400 every time. **BREAKING** for scripts that pass it.
   - Messages go to stderr. A failed download gives a non-zero exit code. `--mode both` writes its result file.
   - Tests run in CI. Packages publish on a version tag, not on every push to master.
   - The licence files agree (the owner chooses the licence).
   - Python 3.10 support stops (end of life on 2026-10-01). pandas, numpy and pyarrow are removed. **BREAKING** for Python 3.10 users.
2. **Find and fetch** (release 0.3.0): new `biodbcore find` and `biodbcore fetch` commands on one core, for genomes, reads and VCF files. Search by organism name, taxonomy id or accession. A preview shows source, size, format and checksum. Each fetched file gets a source record. "Nothing found" is an answer. Sources load through a small plugin seam.
3. **MCP server** (release 0.4.0): `biodbcore serve` exposes the same core as MCP tools over stdio.
4. **Proteins and structures** (release 0.5.0): UniProt sequences, AlphaFold models and RCSB PDB files.
5. **Local BLAST+** (release 1.0.0): BLAST a sequence against a fetched file or a local FASTA file.

Today's `--mode` options keep working in all 1.x releases, with a deprecation notice. They go in 2.0.

Changed from the first scope:

- **Online NCBI BLAST is out of version 1.** Three test jobs were still waiting after 32 to 48 minutes, so no check can prove it. The contact email setting moves out with it, because only online BLAST needs it.
- **VCF files come only from ENA in version 1.** ENA also holds the EVA study files. Ensembl and ClinVar VCF files come later.
- **The plugin seam ships without an external plugin.** The built-in sources use it, and a test plugin proves it.
- **PyNCBI is not used.** See `design.md`, decision D2.

Later, not in version 1: online NCBI BLAST and the contact email, the ToolUniverse plugin, MRS as an optional source, Foldseek, alignment, variant effect, Radboud datasets, Ensembl and ClinVar VCF files.

## Capabilities

### New Capabilities

- `legacy-cli`: the repaired `biodbcore --mode refseq|ena|both` command and its result files.
- `data-find`: find data items by organism or accession, with a preview and a clear "nothing found" answer.
- `data-fetch`: download the files of an item with a size limit, resume, checksum and a source record.
- `genomes`: reference genome search and files from NCBI.
- `reads`: sequencing run search and FASTQ files from ENA.
- `variants`: VCF file search and files from ENA analyses.
- `proteins`: protein sequences from UniProt and structures from AlphaFold and RCSB PDB.
- `local-blast`: BLAST+ on the user's machine against fetched or local FASTA files.
- `mcp-server`: the MCP tools over stdio.
- `source-plugins`: the plugin seam for sources and tools.
- `distribution`: licence, supported Python versions, packages, Docker image and publishing.

### Modified Capabilities

None. The repository has no specs yet.

## Impact

- Code: all of `src/biodbcore/` changes. New modules for the core, sources, CLI and MCP server. New `tests/`.
- Dependencies: remove pandas, numpy, pyarrow and their pinned helpers. Add `mcp` (2.x), `filelock`. BLAST+ is an external program.
- Users: conda (`luppo` channel) and Docker Hub (`luppo/biodbcore`) users get new releases. Details in `design.md`, Outside effects.
- Publishing: the two GitHub workflows change.
