# Design

## Context

Read `proposal.md` for the reason for this change. This section gives the facts that shape the design. Marks: `💡 likely correct` means the evidence supports it but it was not run. `⚠️ needs verification` means it is not proven, with the reason.

### Today's code (commit `1b8dd90`, version 0.1.3)

- `biodbcore.py`: one command. `--mode refseq|ena|both`, `--taxonomy_id`, `--outdir` are required. It writes `<mode>_results.json` in the output folder.
- `refseq_retriver.py`: downloads `assembly_summary_refseq.txt` (263 MB) into the output folder, parses it with pandas, takes the first Complete or Chromosome row for `species_taxid`.
  - NCBI paths now end in `/`. The code takes the last path part as the file name, gets an empty string, and gets HTTP 404. This happens for every species.
  - `comment="#"` cuts 27,472 rows. Without the cut, sizes are `int64` and `json.dump` fails.
  - For 2,592 of 10,422 species the first row is not the reference genome. Examples: *K. pneumoniae* 573, rat 10116, zebrafish 7955.
  - The cached summary never refreshes.
- `ena_searcher.py`: one ENA search, `limit=10000`, sorted locally. ENA returns rows in no fixed order, so the "best" run changes between calls. Downloads use `http://`. An existing file is accepted without a check, so a partial file counts as complete.
  - Platform names such as `pacbio`, `nanopore`, `hiseq` match 0 runs. ENA gives no error. The `--help` example uses `pacbio`.
  - `--assembly_quality` always gets HTTP 400 from ENA.
- `pipeline.py`: `both` returns nothing, so no result file. Failed downloads still exit 0. Without a genome size the coverage filter is dropped with only a soft message. `all_files_flat` lists every file in the folder.
- All messages are `print()` to stdout. MCP over stdio needs stdout for protocol messages only.
- `LICENSE` is GPL-3.0. `setup.py` and `conda/meta.yaml` say MIT. All commits have one author email.
- No tests. The README has two lines.
- Both workflows publish on every push to master, with no test step.

### Sources (checked by running, 2026-12-30)

| Source | Search | Size before download | Checksum | Resume |
|---|---|---|---|---|
| NCBI Datasets v2 | by taxon or name, `filters.reference_only=true` | in the report | only in its zip | no |
| NCBI genomes FTP | through the Datasets `links` call (`FTP_LINK`) | Content-Length | `md5checksums.txt` | yes |
| ENA reads | by taxon, filters | `fastq_bytes` | `fastq_md5` | yes |
| ENA analysis VCF | `tax_tree(<id>) AND analysis_type="SEQUENCE_VARIATION"` | `submitted_bytes` | `submitted_md5` | yes |
| UniProt REST | by accession or organism | no | no | no |
| AlphaFold | by UniProt accession | from a range reply | `x-goog-hash`, not compared | yes, gzip form only |
| RCSB PDB | by PDB id | Content-Length | no documented checksum | `.cif.gz` yes |

- Datasets `reference_only` returns GCF_000240185.1 for *K. pneumoniae* 573 and GCF_052040795.2 for zebrafish 7955, the right ones. It returns 2 reference genomes for *E. coli* 562 and 1 for the strain id 559292.
- Datasets resolves the name "Saccharomyces cerevisiae" to taxon 4932.
- ENA `limit=0` returns all matching rows. ENA rejects `sortFields` with HTTP 400. All 120,405 yeast WGS runs with two fields came in 2.6 MB in 7.8 s.
- ENA has 0 VCF analyses for *E. coli* 562.
- ENA `controlledVocab` lists the valid values for `instrument_platform` and `library_strategy`.
- AlphaFold answers 403 to curl's default client name and 200 to Python `requests`.
- Rate limits: NCBI Datasets 5 requests per second without a key, 10 with a key. ENA 50 per second. RCSB "a handful" per second. No limit found for UniProt and AlphaFold.
- Local BLAST+ 2.17.0 ran: a database of 6,733 yeast proteins in under 1 s, `blastp` in 0.5 s, `blastn` of 1 kb against the yeast genome in 0.8 s.
- Online NCBI BLAST: 3 jobs were accepted and were still waiting after 32 to 48 minutes. No result was seen.
- A throwaway prototype ran in Docker: genome download through PyNCBI, VCF by taxon for yeast, Arabidopsis, mouse and human, checksum refusal, resume after `kill -9` with a correct final MD5, an AlphaFold file, local `blastp` and `blastn` with a negative control, one real MCP stdio call, and the same code as a ToolUniverse plugin.

### Tools and versions

- `mcp` 2.4.1 on PyPI and conda-forge needs Python 3.11 or later. In 2.x, `FastMCP` is renamed `MCPServer`. The SDK has an in-memory client for tests.
- Python 3.10 reached end of life on 2026-10-01. pyarrow 19 does not build on 3.14.
- BLAST+: bioconda `blast` 2.17.0. Debian trixie `ncbi-blast+` 2.16.0.
- PyNCBI 1.0.0: MIT, no runtime dependencies, one main author, 3 stars, released 2026-10-25. Its genome download uses the Datasets zip.

## Goals / Non-Goals

**Goals:**

- One core package that the CLI, the MCP server and a later ToolUniverse plugin call in the same way.
- A file on disk is complete and checked, or it is not at its final path.
- Every answer is deterministic for the same remote data.
- Existing CLI calls keep working through 1.x, with the repairs.

**Non-Goals:**

- No general web search, no literature search.
- No online BLAST, no job queue, no background downloads.
- No Windows test in CI. 💡 likely correct: the code has no POSIX-only call, but nobody runs it on Windows.
- No telemetry.

## Surfaces

Every entry point, reader, sender and store. Each row has a decision and the tasks that cover it.

| Surface | Kind | Today | Decision | Tasks |
|---|---|---|---|---|
| `biodbcore --mode ...` | entry point (CLI) | only command | keep through 1.x as legacy, deprecation notice on stderr | 1.3 to 1.9, 2.8 |
| `biodbcore find`, `fetch`, `sources`, `blast`, `serve` | entry point (CLI) | absent | new | 2.8, 3.1, 5.3 |
| `from biodbcore import Pipeline` | entry point (Python) | exported | keep through 1.x, same arguments, runs the repaired code | 1.9 |
| `biodbcore.core` functions | entry point (Python) | absent | new, the API for CLI, MCP and ToolUniverse | 2.1 to 2.7, 2.9 |
| MCP server over stdio | entry point | absent | new | 3.1 to 3.5 |
| Docker image `luppo/biodbcore` | entry point | no ENTRYPOINT | keep no ENTRYPOINT, add BLAST+ | 1.12, 5.4 |
| conda package `luppo/biodbcore` | entry point | MIT label, Python 3.10 to 3.12 | new versions, Python 3.11 to 3.13 | 1.12, 1.13 |
| NCBI assembly summary file | reader | 263 MB download | remove | 1.3 |
| NCBI Datasets v2 | reader | absent | new (genome search, taxon name) | 1.3, 2.3 |
| NCBI genomes FTP | reader | used with a broken path | use with `md5checksums.txt` | 1.3 |
| ENA portal API | reader | one search, 10,000 rows | full ranked search, valid names, https files | 1.4, 1.5, 2.5, 2.6 |
| UniProt, AlphaFold, RCSB | reader | absent | new | 4.1 to 4.3 |
| BLAST+ programs | reader (subprocess) | absent | new, found on `PATH` | 5.1, 5.2 |
| HTTP requests to all sources | sender | no timeout, default client name | timeout, rate limit, client name `biodbcore/<version>` | 1.2 |
| Data files in the output folder | store | written in place | `.part` file, check, then rename | 1.2 |
| `<mode>_results.json` | store | `refseq`, `ena`; never `both` | keep the names and keys, add `failed`, write all three | 1.7 |
| `assembly_summary_refseq.txt`, `.parquet` | store | in each output folder | no longer written; old copies stay | 1.3, 1.14 |
| Source record `<file>.biodbcore.json` | store | absent | new, one per data file | 2.2 |
| BLAST database folder | store | absent | new, next to the FASTA file | 5.1 |
| Settings | store | none | environment variables only | 2.7 |
| stdout | log | all messages | result only (text or JSON) | 1.8, 3.1 |
| stderr | log | tqdm bars | messages, progress, warnings | 1.8 |
| MCP tool descriptions | model input | absent | fixed text, mocked below | 3.2 |
| MCP tool results | model input | absent | metadata and paths only, never file content, free text cut to 200 characters | 3.3 |
| GitHub workflows | sender (publish) | every push to master | test job, publish on tag `v*` | 1.13 |
| README | docs | 2 lines | usage for each milestone | 1.14, 2.10, 3.5, 4.4, 5.5 |

## Cases

The owner confirms this table.

| Case | What happens |
|---|---|
| Organism has one reference genome | `find` returns it first, marked `reference`. Legacy `refseq` downloads it. |
| Organism has several reference genomes (*E. coli* 562 has 2) | `find` lists all. Legacy `refseq` takes the lowest accession and names the others on stderr. |
| Organism has no reference genome | `find` returns "no reference genome" and lists up to `--max_results` other assemblies. Legacy `refseq` exits 1 with that message. |
| Taxonomy id of a strain (559292) | Datasets returns the reference of the strain. ⚠️ needs verification for strains whose reference belongs to the species only: one id was tested. |
| Organism name matches several taxa | `find` returns the candidates with their ids and downloads nothing. |
| Unknown name or taxonomy id | Error "unknown organism", exit 2. |
| Nothing of that kind for the organism (VCF for 562) | Answer with zero items, exit 0, text `No variants found for Escherichia coli (562) in ena-variants.` |
| Accession given (GCF_, SRR/ERR/DRR, ERZ, UniProt, PDB id) | The pattern selects the source. An accession that no source accepts gives "unknown accession", exit 2. |
| More than 500,000 matching runs | Reads search stops and asks for filters, exit 2. Yeast without filters (258,780) passes. |
| Coverage filter without a genome size | Error that names `--genome_size_ungapped`, exit 2. |
| Platform or strategy name not in ENA's list | Error with the valid names, exit 2. Known short names map: `pacbio` to `PACBIO_SMRT`, `nanopore` to `OXFORD_NANOPORE`, `iontorrent` to `ION_TORRENT`, `454` to `LS454`, `solid` to `ABI_SOLID`. |
| `--assembly_quality` given | Error "removed: ENA does not support this filter", exit 2. |
| Source gives an MD5 (ENA, NCBI FTP) | MD5 checked. Mismatch: `.part` deleted, file failed. |
| Source gives no MD5 (UniProt, AlphaFold, RCSB) | Size checked when known, gzip test for `.gz`. Record says `checksum: none from source`. |
| Source does not resume (HTTP 200 to a range request) | Download starts again from byte 0. |
| `.part` file exists | Resume from its size. |
| Final file exists with a matching record | Skipped, no request. |
| Final file exists without a record (from 0.1.x) | Checked against the source MD5 or size. Match: record written. Mismatch or no way to check: downloaded again. |
| Total size above the limit (default 2 GB) | `fetch` refuses before the first byte and shows the size and the flag. Legacy mode has no limit and prints the total size first. |
| Size unknown before download | Download stops when it passes the limit. |
| Two fetches of the same file at once | The second fails at once with "already downloading". |
| Source down, timeout, HTTP 5xx | Up to 3 tries with backoff. Then an error that names the source. Other sources in the same `find` still answer, with a warning. |
| HTTP 429 | Wait for `Retry-After` (at most 60 s), then try again, at most 3 times. |
| BLAST+ not installed | Error with the install command, exit 2. |
| BLAST finds no hit | Zero hits, exit 0. |
| MCP call with a path outside the data folder | Refused. |
| No data folder set (`fetch` without `--outdir` and without `BIODBCORE_DATA_DIR`, or `serve` without it) | Error that names both, exit 2. The server does not start. |
| MCP call with a sequence over 100,000 letters | Refused. |

## Names

The owner confirms this table with the overview.

| Concept | Meaning | Code name | Screen name | Follows |
|---|---|---|---|---|
| kind | the type of data | `Kind` | `genome`, `reads`, `variants`, `protein`, `structure` | owner's words |
| source | one remote database that answers searches | `Source` | `ncbi-genomes`, `ena-reads`, `ena-variants`, `uniprot`, `alphafold`, `rcsb` | owner's "sources" |
| tool | a program that works on data | `Tool` | `blast-local` | owner's "tools" |
| item | one thing a search returns (assembly, run, analysis, protein, structure) | `Item` | item, with id `<source>:<accession>` | new |
| remote file | one file of an item, with URL, size, MD5, format | `RemoteFile` | file | new |
| preview | the list of items and files before download | `find()` result | the `find` output | owner's "preview" |
| source record | where a file came from and how it was checked | `SourceRecord` | `<file>.biodbcore.json` | new |
| data folder | where files go | `outdir` | `--outdir`, `BIODBCORE_DATA_DIR` | existing `--outdir` |
| size limit | most bytes one fetch may download | `max_bytes` | `--max_bytes`, `BIODBCORE_MAX_BYTES` | existing `--max_results` style |
| legacy mode | today's `--mode` command | `legacy` | `biodbcore --mode` | existing `--mode` |
| taxonomy id | NCBI taxon number | `taxonomy_id` | `--taxonomy_id` | existing |
| organism name | scientific name | `organism` | `--organism` | new |
| reference genome | the genome NCBI marks as reference | `reference` | `reference` | existing `--reference_genome` |

CLI options use underscores, like the existing options.

## Outside effects

- **conda users (`luppo` channel):** 0.2.0 needs Python 3.11 or later. 3.10 environments keep 0.1.3. The licence field changes if the owner picks a licence other than MIT.
- **Docker Hub users:** `luppo/biodbcore:latest` moves on each release tag, not on each push. The image gets BLAST+ in 1.0.0 (Debian package, ⚠️ needs verification of the size growth: not built). `docker run luppo/biodbcore biodbcore --mode ...` keeps working.
- **Existing output folders:** old `assembly_summary_refseq.txt` (263 MB) and `.parquet` files stay. The README tells users that they can delete them.
- **Scripts that read stdout:** stdout now holds only the result. Messages move to stderr.
- **Scripts that check the exit code:** failed downloads now exit 1. Bad options exit 2.
- **Data sources:** fewer bytes from NCBI (no 263 MB summary per run). The tool stays under each published rate limit.
- **People's data:** none. The tool sends no name, email or key unless the user sets `NCBI_API_KEY`.
- **GitHub:** workflows change. Merging this plan to master starts both publish workflows once with unchanged code, because they run on every push. 💡 likely correct: they publish 0.1.3 again.
- **Other repositories:** none.

## Writes and sends

| Write or send | Repeat | Crash halfway | Two at once |
|---|---|---|---|
| Data file download | Skipped when the record matches. | `.part` stays. The next call resumes. | File lock on `.part`. The second fails at once. |
| Source record | Rewritten. The latest wins. | Written to a temporary file, then renamed. A file without a record is checked again on the next call. | Covered by the data file lock. |
| `<mode>_results.json` | Rewritten. The latest wins. | Temporary file, then renamed. | The latest wins. |
| BLAST database | Reused when the FASTA size and modification time match. | Built in a temporary folder, then renamed. A left temporary folder is removed on the next call. | Lock on the database folder. The second waits up to 10 minutes. |
| HTTP GET to a source | Same answer or newer data. No state on the source side. | Nothing to clean up. | Rate limit per host is per process. Two processes can each use the full rate. |

## Dependencies and milestones

No hard date is given. Python 3.10 is past its end of life, and the Docker image is based on `python:3.10-slim`, so milestone 1 has the most value soonest.

```text
M1 repair (0.2.0)
 └── M2 find and fetch core (0.3.0)
      └── M3 MCP server (0.4.0)
           ├── M4 proteins and structures (0.5.0)
           └── M5 local BLAST+ (1.0.0)
```

- M1 builds the downloader, logging, HTTP client and tests. M2 reuses them.
- M2 moves the M1 genome and reads code behind the `Source` interface. Legacy mode then calls the core.
- M3 exposes the M2 core. It adds no new data.
- M4 and M5 each add a source or tool with its CLI command and its MCP tool. They do not depend on each other. M5 can use files that M4 fetches, but a local FASTA file is enough.

## Decisions

### D1. One change, five milestones, one release each

Each milestone is a group in `tasks.md` and ships alone. Alternative: five OpenSpec changes. Rejected, because the names, cases and surfaces tables are shared.

### D2. Own code for genomes and reads, not PyNCBI

Recommendation: own code.

- PyNCBI downloads genomes as the Datasets zip. That zip has no resume and no checksum before download. BioDbCoRe needs the genomes FTP file with `md5checksums.txt` anyway.
- PyNCBI is NCBI-only. Reads come from ENA, which gives MD5, size and https files.
- The own code is two Datasets calls and one FTP folder read, on the shared downloader.
- PyNCBI has one main author and 3 stars. A dependency adds risk for little code.
- Alternative: PyNCBI as a library for the search only. Rejected: the search is one call.

### D3. Genome: Datasets search, FTP file

1. Resolve a name to a taxonomy id with Datasets `taxonomy/taxon/<name>`.
2. Search `genome/taxon/<id>/dataset_report?filters.reference_only=true`.
3. Without a reference, search again without the filter, ordered by assembly level, then accession.
4. Get the folder from `genome/accession/<acc>/links` (`FTP_LINK`).
5. Read `md5checksums.txt` and take `<acc>_<name>_genomic.fna.gz`.

Sizes for legacy results come from the report (`total_sequence_length`, `total_ungapped_length`) as integers.

### D4. Reads: full ranked search

ENA cannot sort. The reads source asks `/count` first, then gets all matching rows with few fields (`limit=0`), and ranks them locally. Rank: strategy (WGS, Synthetic-Long-Read, Hi-C, others), platform (PACBIO_SMRT, ILLUMINA, others), `base_count` descending, `run_accession` ascending. Then it gets full fields for the top rows. Above 500,000 rows it asks for filters. `tax_eq` stays the default, as today. `--include_subtaxa` uses `tax_tree`.

### D5. One downloader

`requests` with a stream, a `Range` header for an existing `.part`, timeouts of 10 s to connect and 60 s to read. It checks size and MD5, runs a gzip test when no MD5 exists, then renames. `filelock` gives a lock that the operating system releases after a crash. The prototype proved resume after `kill -9` and checksum refusal.

Rate limit per host, in requests per second: NCBI 3 (8 with `NCBI_API_KEY`), ENA 10, RCSB 2, all other hosts 2. Each is below the published limit, or low where none was found.

Layout of new fetches: `<outdir>/<kind>/<accession>/<file>`, with the record next to each file. Legacy mode keeps the 0.1.3 layout.

### D6. Source record per file

One JSON file next to each data file. One file per data file means no shared file to lock. Fields: `item`, `source`, `accession`, `url`, `bytes`, `md5_expected`, `md5_actual`, `check` (`md5`, `size`, `gzip`, `none`), `fetched_at` (UTC), `biodbcore_version`, `query`.

### D7. MCP calls are synchronous

`fetch_data` blocks until the files are done and sends progress notifications. A client timeout leaves a `.part` file, and the next call resumes it. Alternative: background jobs with a status call. Rejected for version 1: more state, and resume already covers a lost call.

### D8. Plugin seam: Python entry points

Two entry point groups, `biodbcore.sources` and `biodbcore.tools`. The built-in sources register the same way. A plugin that fails to load gives a warning on stderr, and the rest still works. Alternative: a plugin folder like ToolUniverse. Rejected: entry points need no file scan and work with pip and conda.

### D9. Legacy CLI through 1.x

`biodbcore --mode` maps to the core: `refseq` to the genome source, `ena` to the reads source, `both` to both. It keeps the old layout: the genome in `--outdir`, reads in `--outdir/<run>/`. It keeps the old result file names and keys. From 0.3.0 it prints one deprecation line on stderr, because `biodbcore fetch` exists only from then. It goes in 2.0.

| Option | 0.2.0 and later 1.x |
|---|---|
| `--mode refseq` | works again (Datasets reference genome) |
| `--mode ena` | works, ranked full search, https, checks |
| `--mode both` | works and writes `both_results.json` |
| `--taxonomy_id`, `--outdir` | unchanged |
| `--reference_genome`, `--sequence_dir` | unchanged |
| `--genome_size_ungapped` | unchanged |
| `--library_strategy`, `--instrument_platform` | validated, short names mapped |
| `--minimum_coverage`, `--maximum_coverage` | error without a genome size |
| `--max_results` | unchanged, default 1 |
| `--assembly_quality` | removed, error |

### D10. Licence (owner decides)

- **MIT (recommended):** anyone can use, change and include the code, also in closed tools, if they keep the copyright notice. The published conda package already says MIT. ToolUniverse (Apache-2.0) can include MIT code.
- **GPL-3.0 (keep the file):** anyone who ships a changed copy must publish its source under GPL-3.0. Closed tools cannot include it. ToolUniverse cannot include the code in its own repository. A separate plugin package is still possible.
- **Apache-2.0:** like MIT, with an explicit patent grant. Same licence as ToolUniverse.

All commits have one author email, so the owner can change the licence alone.

### D11. Publish on a version tag

Both workflows run tests first and publish only on a tag `v*`. Alternative: keep publishing on each push. Rejected: a half-done milestone would reach users.

### D12. Python 3.11 to 3.14

`mcp` 2.x needs 3.11. 3.10 is past its end of life. Removing pyarrow makes 3.14 possible.

### D13. BLAST+ is external

BLAST+ is found on `PATH`. The Docker image installs it. pip and conda do not, because many users only download. The error message gives `conda install -c bioconda blast`.

## Mocks

The wording below is a decision. CLI output, stderr lines marked `(stderr)`:

```text
$ biodbcore find --kind variants --organism "Escherichia coli"
No variants found for Escherichia coli (562) in ena-variants.

$ biodbcore find --kind genome --taxonomy_id 4932
ITEM                              REFERENCE  FILES  SIZE      CHECKSUM
ncbi-genomes:GCF_000146045.2 R64  yes        1      3.8 MB    md5
Fetch with: biodbcore fetch ncbi-genomes:GCF_000146045.2 --outdir <folder>

$ biodbcore fetch ena-reads:SRR9330836 --outdir data
(stderr) Refused: SRR9330836 has 2 files, 41.2 GB in total. The limit is 2 GB.
(stderr) To fetch it, add --max_bytes 45GB.

$ biodbcore --mode refseq --taxonomy_id 4932 --outdir data
(stderr) Deprecated: "biodbcore --mode" goes in version 2.0. Use "biodbcore fetch".

(stderr) Checksum mismatch for SRR123_1.fastq.gz: expected 36052d14..., got 9f1c0a2b.... The partial file is deleted.

$ biodbcore blast --query q.fa --database yeast.fa
(stderr) BLAST+ is not installed. Install it with: conda install -c bioconda blast
```

The sizes and checksums in these mocks are illustrations, not measured values, except the ones named in the specs.

MCP tool descriptions (model input):

| Tool | Description |
|---|---|
| `find_data` | Find biological data files (genome, reads, variants, protein, structure) for an organism or an accession. Returns items with source, size, format and checksum. Downloads nothing. |
| `fetch_data` | Download the files of one item from find_data into the data folder. Resumes partial files and checks checksums. Refuses files above max_bytes. Returns paths, not file content. |
| `blast_local` | Run local BLAST+ for one sequence against a FASTA file in the data folder. Returns the top hits. |
| `list_sources` | List the data sources and tools that are installed, with the kinds each one serves. |

Arguments: `find_data(kind, organism, taxonomy_id, accession, filters, max_results=10)`, with one of `organism`, `taxonomy_id` or `accession`. `fetch_data(item, subfolder, max_bytes)`. `blast_local(sequence, database, max_hits=10, evalue=1e-5)`. `list_sources()`.

Text from a source (study titles, descriptions) goes to the model as data, cut to 200 characters.

## Risks / Trade-offs

- [ENA or NCBI changes a field or a path, as the trailing `/` did] → Unit tests use saved answers. A live smoke test in Docker runs before each release (task 1.12).
- [A full reads search is large for big organisms] → `/count` first and the 500,000-row stop.
- [An MCP client times out on a large file] → Resume on the next call. The size limit keeps default calls small.
- [AlphaFold blocks the client name] → A live test checks `biodbcore/<version>`. ⚠️ needs verification: only Python `requests`' default name was tested.
- [Rate limit per process only] → Two processes can exceed a limit. Accepted for version 1.
- [`Pipeline` callers depend on prints or old internals] → Only the constructor arguments and `run()` are kept.

## Migration Plan

1. Release 0.2.0 from a tag after milestone 1. The README lists the breaking changes: Python 3.10, `--assembly_quality`, stdout, exit codes.
2. conda users on Python 3.10 keep 0.1.3 until they upgrade Python.
3. Rollback: users pin `biodbcore=0.1.3` (conda) or `luppo/biodbcore:<old tag>` (Docker). Old tags are not deleted.
4. 2.0 removes legacy mode and `Pipeline`, announced in each 1.x deprecation line.

## Not proven

- ⚠️ Strain ids other than 559292 with Datasets `reference_only`: one id tested.
- ⚠️ AlphaFold with the `biodbcore/<version>` client name: not tested.
- ⚠️ AlphaFold `x-goog-hash` as a file MD5: not compared, so version 1 does not use it.
- ⚠️ Docker image size with BLAST+: not built.
- ⚠️ RCSB search by UniProt accession, and that P00330 lists 4W6Z: other tools linked them, the RCSB search call was not run.
- ⚠️ The FTP file name pattern `<accession>_<name>_genomic.fna.gz` for every assembly: checked for GCF_000146045.2 only.
- ⚠️ An MCP client other than the prototype's small stdio client: not run.
- 💡 Windows: no POSIX-only call is planned, but nothing runs on Windows.
- 💡 A plain push to master republishes 0.1.3: the workflow files say so, no run was watched.

## Improvements (not needed for version 1)

- Genome size for the coverage filter looked up from the reference genome.
- Ensembl and ClinVar VCF files. EVA release VCF files.
- Online NCBI BLAST with the contact email setting.
- A shared rate limit across processes.
- A Docker image that runs as a non-root user.
- A `pyproject.toml` in place of `setup.py`.
- Python 3.15 in the test matrix, after its CI job passes.
