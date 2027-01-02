# Proposal

## Why

BioDbCoRe 0.1.3 downloads a RefSeq genome and ENA reads for one taxonomy id. Today the genome download fails for every species with HTTP 404, and other bugs give wrong or partial files without an error. The owner wants a small standalone tool that finds and downloads biological data files for any organism, runs local BLAST+, and works over the command line, MCP and ToolUniverse. All three call one importable core.

No one uses today's command except one pipeline that pins the old package and image (see `design.md`, Outside effects). So version 1 replaces the code and keeps no compatibility with 0.1.3.

The tested facts behind this proposal are in `design.md`, section Context.

## What Changes

Version 1 has four milestones. Each milestone works alone, and all four ship together as release 1.0.0.

1. **Find and fetch genomes, reads and VCF files**
   - New `biodbcore find` and `biodbcore fetch` commands on one core. The old `--mode` command and its code go. **BREAKING**
   - Search by organism name, taxonomy id or accession. A preview shows source, size, format and checksum. "Nothing found" is an answer.
   - Genomes: the NCBI reference genome, from the NCBI genomes FTP with its MD5.
   - Reads: ENA runs in a fixed ranked order, valid ENA filter names, https files with their MD5.
   - VCF files: ENA analyses of variation, with ENA's sizes and MD5s.
   - One downloader: size limit, resume, checksum, and a source record for each file.
   - Messages on stderr, clear exit codes, tests, one licence (MIT, proposed until the owner confirms), publishing only on a version tag, Python 3.11 or later.
2. **MCP server and ToolUniverse plugin**: `biodbcore serve` exposes the core as MCP tools over stdio. The extra `biodbcore[tooluniverse]` adds the same functions as ToolUniverse tools through ToolUniverse's plugin entry point.
3. **Proteins and structures**: UniProt sequences, AlphaFold models and RCSB PDB files.
4. **Local BLAST+** (release 1.0.0): BLAST a sequence against a fetched file or a local FASTA file.

Changed from the first scope:

- **No compatibility with 0.1.3.** No `--mode`, no old result files, no migration.
- **VCF files are in milestone 1**, with genomes and reads.
- **ToolUniverse is in version 1**, as a plugin in milestone 2 on the same core. BioDbCoRe works without it. A contribution to the ToolUniverse repository is a separate last step that needs the owner's go and wording.
- **Online NCBI BLAST is out of version 1.** Three test jobs were still waiting after 32 to 48 minutes, so no check can prove it. The contact email setting moves out with it, because only online BLAST needs it.
- **VCF files come only from ENA in version 1.** ENA also holds the EVA study files. Ensembl and ClinVar VCF files come later.
- **The plugin seam ships without an external plugin.** The built-in sources use it, and a test plugin proves it.
- **PyNCBI is not used.** See `design.md`, decision D2.

Later, not in version 1: online NCBI BLAST and the contact email, MRS as an optional source, Foldseek, alignment, variant effect, Radboud datasets, Ensembl and ClinVar VCF files.

## Capabilities

### New Capabilities

- `cli`: the `find`, `fetch`, `sources`, `serve` and `blast` commands, their output and their exit codes.
- `data-find`: find data items by organism or accession, with a preview and a clear "nothing found" answer.
- `data-fetch`: download the files of an item with a size limit, resume, checksum and a source record.
- `genomes`: reference genome search and files from NCBI.
- `reads`: sequencing run search and FASTQ files from ENA.
- `variants`: VCF file search and files from ENA analyses.
- `proteins`: protein sequences from UniProt and structures from AlphaFold and RCSB PDB.
- `local-blast`: BLAST+ on the user's machine against fetched or local FASTA files.
- `mcp-server`: the MCP tools over stdio.
- `tooluniverse-plugin`: the same functions as ToolUniverse tools, as an optional extra.
- `source-plugins`: the plugin seam for sources and tools.
- `distribution`: licence, supported Python versions, packages, Docker image and publishing.

### Modified Capabilities

None. The repository has no specs yet.

## Impact

- Code: `src/biodbcore/` is replaced. New modules for the core, sources, CLI and MCP server. New `tests/`.
- Dependencies: remove pandas, numpy, pyarrow and their pinned helpers. Add `mcp` (2.x) and `filelock`. `tooluniverse` only in the optional extra `tooluniverse`. BLAST+ is an external program.
- Packages: new versions on anaconda.org (`luppo` channel) and Docker Hub (`luppo/biodbcore`), and a new project on PyPI (`biodbcore`). Old versions and tags stay.
- Publishing: the two GitHub workflows change, and a PyPI workflow is added.
- Licence: `LICENSE` changes from GPL-3.0 to MIT, proposed until the owner confirms.
