# Design

## Context

Read `proposal.md` for the reason for this change. This section gives the facts that shape the design. Marks: `💡 likely correct` means the evidence supports it but it was not run. `⚠️ needs verification` means it is not proven, with the reason.

### Today's faults (commit `1b8dd90`, version 0.1.3)

Version 1 replaces this code. These faults are the reason, and the new code must not repeat them.

- Genome download gets HTTP 404 for every species: NCBI paths now end in `/`, and the code takes an empty file name.
- The genome is the first summary row, not the reference genome. This is wrong for 2,592 of 10,422 species, for example *K. pneumoniae* 573, rat 10116 and zebrafish 7955.
- The 263 MB assembly summary is parsed with pandas, `comment="#"` cuts 27,472 rows, and the cache never refreshes.
- An existing file is accepted without a check, so a partial file counts as complete. No checksum is checked. Reads use `http://`.
- The ENA search takes 10,000 rows in no fixed order, so the "best" run changes between calls.
- Platform names such as `pacbio` and `hiseq` match 0 runs without an error. `assembly_quality` always gets HTTP 400.
- Failed downloads exit 0. A coverage filter without a genome size is dropped with only a soft message.
- All messages go to stdout, which MCP over stdio needs for protocol messages only.
- `LICENSE` is GPL-3.0, while `setup.py` and `conda/meta.yaml` say MIT. All commits have one author email.
- No tests. Both workflows publish on every push to master, with no test step.

### Sources (checked by running, 2026-12-30)

| Source | Search | Size before download | Checksum | Resume |
|---|---|---|---|---|
| NCBI Datasets v2 | by taxon or name, `filters.reference_only=true` | in the report | only in its zip | no |
| NCBI genomes FTP | through the Datasets `links` call (`FTP_LINK`) | Content-Length | `md5checksums.txt` | yes |
| ENA reads | by taxon, filters | `fastq_bytes` | `fastq_md5` | yes |
| ENA analysis VCF | `tax_tree(<id>) AND analysis_type="SEQUENCE_VARIATION"` | `submitted_bytes` | `submitted_md5` | yes |
| UniProt REST | by accession, or `taxonomy_id:<id> AND reviewed:true` with the count in `X-Total-Results` | no (chunked) | no | no: without an MD5, each try starts again |
| AlphaFold | `api/prediction/<UniProt accession or model id>` | no | `x-goog-hash`, not compared | no: without an MD5, each try starts again |
| RCSB PDB | search API by UniProt accession, GraphQL by PDB id | Content-Length, not read before download | no documented checksum | no: without an MD5, each try starts again |

- Datasets `reference_only` returns GCF_000240185.1 for *K. pneumoniae* 573 and GCF_052040795.2 for zebrafish 7955, the right ones. It returns 2 reference genomes for *E. coli* 562 and 1 for the strain id 559292.
- Datasets resolves the name "Saccharomyces cerevisiae" to taxon 4932.
- ENA `limit=0` returns all matching rows. ENA rejects `sortFields` with HTTP 400. All 120,405 yeast WGS runs with two fields came in 2.6 MB in 7.8 s.
- ENA has 0 VCF analyses for *E. coli* 562.
- ENA `controlledVocab` lists the valid values for `instrument_platform` and `library_strategy`.
- AlphaFold answers 403 to curl's default client name, and 200 to Python `requests` and to `biodbcore/0.2.0`.
- AlphaFold lists two models for P00330: `AF-P00330-F1` (provider GDM, version 6) and `AF-0000000002907915` (provider ATBC, for a Salmonella sequence). BioDbCoRe keeps only ids of the form `AF-<accession>-F<n>`.
- AlphaFold serves its stored gzip form only for `Accept-Encoding: gzip`, and only that form answers a range request (206). UniProt adds a second gzip layer for `Accept-Encoding: gzip` and then answers a range request with 200. So each file states the encoding to ask for, and the downloader saves the bytes as sent.
- UniProt has 6,733 reviewed proteins for 559292 and 7,919 for 4932, because `taxonomy_id:4932` includes the strains. The stream of 559292 is 2,009,999 bytes of gzip with 6,733 sequences.
- RCSB search by UniProt accession P00330 gives 7NTM, 7KCB, 5ENV and 4W6Z. An unknown accession gives HTTP 204. GraphQL leaves out an unknown PDB id (1AAA) and answers a field error with HTTP 200 and `errors`.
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

- One core package that the CLI, the MCP server and the ToolUniverse plugin call in the same way.
- A file on disk is complete and checked, or it is not at its final path.
- Every answer is deterministic for the same remote data.

**Non-Goals:**

- No compatibility with 0.1.3: no `--mode` command, no old result files, no old folder layout.
- No general web search, no literature search.
- No online BLAST, no job queue, no background downloads.
- No Windows test in CI. 💡 likely correct: the code has no POSIX-only call, but nobody runs it on Windows.
- No telemetry.

## Surfaces

Every entry point, reader, sender and store. Each row has a decision and the tasks that cover it.

| Surface | Kind | Today | Decision | Tasks |
|---|---|---|---|---|
| Today's code (`biodbcore.py`, `db/`) | entry point (CLI, Python) | `--mode` command, `Pipeline` export | remove | 1.13 |
| `biodbcore find`, `fetch`, `sources` | entry point (CLI) | absent | new | 1.10 |
| `biodbcore serve`, `blast` | entry point (CLI) | absent | new | 2.1, 4.3 |
| `biodbcore.core` functions | entry point (Python) | absent | new, the API for CLI, MCP and ToolUniverse | 1.3 to 1.9, 1.11 |
| MCP server over stdio | entry point | absent | new | 2.1 to 2.5 |
| ToolUniverse plugin (entry point group `tooluniverse.plugins`) | entry point (Python) | absent | new, optional extra `tooluniverse` | 2.6 to 2.9 |
| Docker image `luppo/biodbcore` | entry point | no ENTRYPOINT, Python 3.10 | ENTRYPOINT `biodbcore`, Python 3.12, BLAST+ from 1.0.0, old tags stay | 1.13, 4.4 |
| conda package `luppo/biodbcore` | entry point | MIT label, Python 3.10 to 3.12 | new versions for Python 3.11 to 3.14, old versions stay | 1.13, 1.15 |
| `requirements.txt`, `environment.yml` | docs | out of step with `setup.py` | remove, `setup.py` is the one list | 1.13 |
| NCBI assembly summary file | reader | 263 MB download | not used | 1.13 |
| NCBI Datasets v2 | reader | absent | genome search, taxon name | 1.5, 1.6 |
| NCBI genomes FTP | reader | used with a broken path | genomic FASTA with `md5checksums.txt` | 1.6 |
| ENA portal API | reader | one search, 10,000 rows | full ranked search, valid names, https files, VCF analyses | 1.7, 1.8 |
| UniProt, AlphaFold, RCSB | reader | absent | new | 3.1 to 3.3 |
| BLAST+ programs | reader (subprocess) | absent | new, found on `PATH` | 4.1, 4.2 |
| HTTP requests to all sources | sender | no timeout, default client name | timeout, rate limit, client name `biodbcore/<version>` | 1.2 |
| Data files in the data folder | store | written in place | `.part` file, check, then rename | 1.2 |
| Source record `<file>.biodbcore.json` | store | absent | new, one per data file | 1.4 |
| BLAST database folder | store | absent | new, next to the FASTA file | 4.1 |
| Settings | store | none | environment variables only | 1.9 |
| stdout | log | all messages | result only (text or JSON) | 1.10, 2.1 |
| stderr | log | tqdm bars | messages, progress, warnings | 1.10 |
| MCP tool descriptions and ToolUniverse tool configs | model input | absent | fixed text, mocked below, the same for both | 2.2, 2.6 |
| MCP tool results | model input | absent | metadata and paths only, never file content, free text cut to 200 characters | 2.3, 2.7 |
| GitHub workflows | sender (publish) | every push to master | test job, publish on tag `v*` | 1.15 |
| ToolUniverse repository | sender (contribution) | absent | nothing is sent without the owner's go and wording | 6.1 |
| README | docs | 2 lines | usage for each milestone | 1.16, 2.5, 2.9, 3.4, 4.5 |

## Cases

The owner confirms this table.

| Case | What happens |
|---|---|
| Organism has one reference genome | `find` returns it first, marked `reference`. |
| Organism has several reference genomes (*E. coli* 562 has 2) | `find` lists all, marked `reference`, lowest accession first. |
| Organism has no reference genome | `find` says "no reference genome" and lists up to `--max_results` other assemblies. |
| Taxonomy id of a strain (559292) | Datasets returns the reference of the strain. ⚠️ needs verification for other strains: one id was tested. |
| Organism name matches several taxa | `find` returns the candidates with their ids and no items. The CLI exits 2. |
| Unknown name or taxonomy id | Error "unknown organism", exit 2. |
| Nothing of that kind for the organism (VCF for 562) | Zero items, exit 0, text `No variants found for Escherichia coli (562) in ena-variants.` |
| Accession given (GCF_, SRR/ERR/DRR, ERZ, PRJEB, UniProt, PDB id) | The pattern selects the sources. Every source that accepts it answers: a UniProt accession gives the protein and its structures. `--kind` keeps one kind. An accession that no source accepts gives "unknown accession", exit 2. |
| Structure by organism | Error "Structures are found by UniProt accession or PDB id, not by organism.", exit 2. |
| Merged, demerged or deleted UniProt accession (Q15086, P62988) | No item, and a note that names the active accessions: `Q15086 is no longer an active UniProt entry (merged). Use P04637.` |
| UniProt accession with isoform models in AlphaFold (P04637) | Every model is an item, `AF-P04637-F1` and `AF-P04637-2-F1` to `AF-P04637-9-F1`. An entry whose `uniprotAccession` or file address belongs to another model is left out or refused. |
| Answer that is not JSON, or lacks a field | Source error with the source name. The other sources still answer. |
| Organism without reviewed UniProt proteins | Zero items, exit 0, with the note `UniProt lists no reviewed proteins for <organism>.` |
| More than 500,000 matching runs | Reads search stops and asks for filters, exit 2. Yeast without filters (258,780) passes. |
| Coverage filter without a genome size | Error that names `--genome_size_ungapped`, exit 2. |
| Platform or strategy name not in ENA's list | Error with the valid names, exit 2. Short names map: `pacbio` to `PACBIO_SMRT`, `nanopore` to `OXFORD_NANOPORE`, `iontorrent` to `ION_TORRENT`, `454` to `LS454`, `solid` to `ABI_SOLID`. |
| Source gives an MD5 (ENA, NCBI FTP) | MD5 checked. Mismatch: `.part` deleted, fetch fails, exit 1. |
| Source gives no MD5 (UniProt, AlphaFold, RCSB) | Size checked when known, gzip test for `.gz`. Record says `checksum: none from source`. |
| Source does not resume (HTTP 200 to a range request) | Download starts again from byte 0. |
| `.part` file exists | Resume from its size when the source gives an MD5. Without an MD5, start again from byte 0, because nothing ties the `.part` file to the current revision. |
| Final file exists with a matching record and MD5 | Skipped, no request. |
| Final file exists with a matching record, but its MD5 changed | Downloaded again, and counted against the size limit. |
| Final file exists without a record (crash between rename and record) | Checked against the source MD5. Match: record written. Mismatch or no MD5 from the source: downloaded again. |
| Total size above the limit (default 2 GB) | `fetch` refuses before the first byte and shows the size and the flag, exit 2. |
| Size unknown before download | Download stops when it passes the limit, exit 1. |
| Two fetches of the same file at once | The second fails at once with "already downloading", exit 1. |
| Source down, timeout, HTTP 5xx | 3 retries (4 tries) with backoff. Then an error that names the source. Other sources in the same `find` still answer, with a warning. When every source of the kind fails, `find` fails with exit 1. |
| HTTP 429 | Wait for `Retry-After` (at most 60 s), then try again, at most 3 times. |
| No data folder set (`fetch` without `--outdir` and without `BIODBCORE_DATA_DIR`, or `serve` without it) | Error that names both, exit 2. The server does not start. |
| BLAST+ not installed | Error with the install command, exit 2. |
| BLAST finds no hit | Zero hits, exit 0. |
| BLAST query and database of different types | `tblastn` for protein against DNA, `blastx` for DNA against protein (D14). |
| BLAST query over 100,000 letters, more than one sequence, or a letter that is not a sequence letter | Refused, exit 2. BLAST+ does not run. |
| BLAST database path that is not a FASTA file | Refused with "not a FASTA file", exit 2. |
| BLAST FASTA file that cannot be read (broken gzip, cut short) or a folder that cannot be written | "Cannot read <file>" or "Cannot write the BLAST database beside <file>", exit 1. |
| BLAST path with a space | BLAST+ gets a link without spaces in a new temporary folder. |
| MCP call with a path outside the data folder | Refused. |
| MCP call with a sequence over 100,000 letters | Refused. |
| MCP call with both `query` and `sequence`, or with neither | Refused: "Give exactly one of query (a FASTA file below the data folder) and sequence." |
| MCP call with a `query` file outside the data folder, above 1 MB, or with more than one sequence | Refused. BLAST+ does not run. |
| ToolUniverse not installed | BioDbCoRe works. Nothing loads the plugin entry point. |
| ToolUniverse tool call with an expected failure | `{"error": <the CLI text>}`, no exception. |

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
| data folder | where files go | `outdir` | `--outdir`, `BIODBCORE_DATA_DIR` | 0.1.3 `--outdir` |
| size limit | most bytes one fetch may download | `max_bytes` | `--max_bytes`, `BIODBCORE_MAX_BYTES` | 0.1.3 `--max_results` style |
| taxonomy id | NCBI taxon number | `taxonomy_id` | `--taxonomy_id` | 0.1.3 `--taxonomy_id` |
| organism name | scientific name | `organism` | `--organism` | new |
| reference genome | the genome NCBI marks as reference | `reference` | `reference` | NCBI term |
| ToolUniverse tool | one core function as a ToolUniverse tool | `biodbcore.tooluniverse` | `BioDbCoRe_find_data`, `BioDbCoRe_fetch_data`, `BioDbCoRe_list_sources`, `BioDbCoRe_blast_local` | ToolUniverse `<Database>_<action>` names |

CLI options use underscores, like the 0.1.3 options.

## Outside effects

- **eukavarizer (`Lupphes/eukavarizer`), the one known user:** its modules `modules/local/biodbcore/ena` and `refseq` call `biodbcore --mode`. They pin the Docker image `luppo/biodbcore:1b8dd90e307a6937b09b9d7088f3b8ec5e8dacc8` and the conda package `luppo::biodbcore=0.1.3`. Nothing changes for it while that tag and that version stay published. This change deletes no old tag or version. 💡 likely correct: its `refseq` module already hits the HTTP 404, because it runs the same code. No change in that repository.
- **Docker Hub:** `latest` moves on each release tag, not on each push. The image has ENTRYPOINT `biodbcore` and gets BLAST+ in 1.0.0: Debian `ncbi-blast+` 2.16.0 makes it grow from 286 MB to 546 MB (built on 2026-12-31).
- **PyPI:** the project `biodbcore` is new. `pip install biodbcore` gets the same package as conda, without BLAST+. The first upload creates the project through a pending trusted publisher that the owner adds on pypi.org.
- **anaconda.org:** new versions need Python 3.11 or later. The licence field stays MIT (design D9).
- **ToolUniverse (`mims-harvard/ToolUniverse`):** a user who installs `biodbcore[tooluniverse]` gets the BioDbCoRe tools in ToolUniverse through its plugin entry point. Nothing changes in that repository. A contribution there is task 6.1 and needs the owner's go and wording.
- **Data sources:** fewer bytes from NCBI (no 263 MB summary per run). The tool stays under each published rate limit.
- **People's data:** none. The tool sends no name, email or key unless the user sets `NCBI_API_KEY`.
- **GitHub:** workflows change. The publish workflows run only on a tag `v*`, so a merge to master publishes nothing.
- **Other repositories:** none.

## Writes and sends

| Write or send | Repeat | Crash halfway | Two at once |
|---|---|---|---|
| Data file download | Skipped when the record matches and an MD5 confirms the file. | `.part` stays. The next call resumes it when the source gives an MD5, and starts again otherwise. | File lock on `.part`. The second fails at once. |
| Source record | Rewritten. The latest wins. | Written to a temporary file, then renamed. A file without a record is checked again on the next call. | Covered by the data file lock. |
| BLAST database | Reused when the FASTA size and modification time match. The stamp file in the database folder holds both and the database type. | Built in `<file>.blastdb.building-*`, the stamp written last, then renamed to `<file>.blastdb`, and the building mark removed after the rename. A rebuild refuses a `<file>.blastdb` that holds more than the stamp, the `db.*` files, the building mark and a Finder `.DS_Store`, and checks this again directly before it removes the old folder. Fetch refuses a target folder in a `*.blastdb` folder. A left building folder is removed on the next call. | Lock `<file>.blastdb.lock` around the build and the search. The second waits up to 10 minutes. |
| HTTP GET to a source | Same answer or newer data. No state on the source side. | Nothing to clean up. | Rate limit per host is per process. Two processes can each use the full rate. |

## Dependencies and milestones

No hard date is given. Today's genome download fails for every species, so milestone 1 has the most value soonest.

```text
M1 find and fetch: genomes, reads and VCF files
 └── M2 MCP server and ToolUniverse plugin
      ├── M3 proteins and structures
      └── M4 local BLAST+ (1.0.0)
           └── (after 1.0.0, only with the owner's go) contribution to the ToolUniverse repository
```

- M1 builds the downloader, the core, the plugin seam, three sources, the CLI, tests and publishing.
- M2 exposes the M1 core over MCP and as ToolUniverse tools. Both call the same core functions. It adds no new data.
- M3 and M4 each add sources or a tool with its CLI command, its MCP tool and its ToolUniverse tool. They do not depend on each other. M4 can use files that M3 fetches, but a local FASTA file is enough.
- The contribution to the ToolUniverse repository is not part of a release. Version 1 works without it.

## Decisions

### D1. One change, four milestones, one release each

Each milestone is a group in `tasks.md` and ships alone. Alternative: four OpenSpec changes. Rejected, because the names, cases and surfaces tables are shared.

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

The item holds the total and the ungapped length from the report (`total_sequence_length`, `total_ungapped_length`) as integers. The reads coverage filter can use them.

### D4. Reads: full ranked search

ENA cannot sort. The reads source asks `/count` first, then gets all matching rows with few fields (`limit=0`), and ranks them locally. Rank: strategy (WGS, Synthetic-Long-Read, Hi-C, others), platform (PACBIO_SMRT, ILLUMINA, others), `base_count` descending, `run_accession` ascending. Then it gets full fields for the top rows. Above 500,000 rows it asks for filters. The default is the exact taxon (`tax_eq`). `--include_subtaxa` uses `tax_tree`.

ENA is the limit of this search, not the ranking. Measured for taxonomy id 4932: 258,780 runs gave 9.5 MB of rows in 22.6 s of a 25.1 s search; with `--library_strategy WGS`, 120,405 runs gave 4.2 MB in 8.1 s of 9.3 s. Once, the same search took 328 s. The ranking needs all rows, and the fields are already the four that it uses, so no faster request gives the same ranking. From 10,000 runs, the source prints `Ranking 258,780 runs from ENA. A long list can take minutes.` on stderr before the long request.

### D5. One downloader

`requests` with a stream, a `Range` header for an existing `.part` of a file with an MD5 from the source (without one, the `.part` file is deleted and the download starts again), timeouts of 10 s to connect and 60 s to read. It sends the `Accept-Encoding` that the file states (`identity` by default, `gzip` for AlphaFold) and saves the bytes as sent, so a resume starts at the exact size of the `.part` file. It checks size and MD5, runs a gzip test when no MD5 exists, then renames. A resumed range must end at the total that the first answer of the same fetch gave (`Content-Length` or `Content-Range`); a range with another total starts the file again. An answer with the type `text/html`, in any letter case, and a file without MD5 whose first bytes, after gzip, are an HTML page, are refused. `filelock` gives a lock that the operating system releases after a crash. The prototype proved resume after `kill -9` and checksum refusal.

Rate limit per host, in requests per second: NCBI 3 (8 with `NCBI_API_KEY`), ENA 10, RCSB 2, all other hosts 2. Each is below the published limit, or low where none was found.

Layout: `<outdir>/<kind>/<accession>/<file>`, with the record next to each file.

### D6. Source record per file

One JSON file next to each data file. One file per data file means no shared file to lock. Fields: `item`, `source`, `accession`, `url`, `bytes`, `md5_expected`, `md5_actual`, `check` (`md5`, `size`, `gzip`, `none`), `checksum` (`md5 from source` or `none from source`), `fetched_at` (UTC), `biodbcore_version`, `query`.

A repeated fetch trusts a present file only after its MD5 matches the source, or the record when the source gives none. A changed file is downloaded again with the message `<file> changed on disk: its MD5 is not <md5>. Downloading it again.` This costs about 3 s per GB on an Apple M4 (measured on 1 GB in Docker), and up to 20 s per GB through a macOS Docker bind mount. The alternative, trusting the record and the size, was rejected: then `already present ... md5` claims a check that did not run.

### D7. MCP calls are synchronous

`fetch_data` blocks until the files are done and sends progress notifications. A client timeout leaves a `.part` file, and the next call resumes it when the source gives an MD5. The download runs in a worker thread. After each 64 kB chunk it checks whether the client cancelled the call, and stops there, so the `.part` file stays. Progress goes out at most every 0.5 s, summed over the files of one call, so it only rises. The server holds one HTTP client for all calls, so the rate limit per host also holds for parallel calls. `find_data` refuses an unknown read filter name and a filter value of the wrong type, because a model, unlike argparse, can send any name. The MCP SDK puts `Error executing tool <name>:` before a `ToolError`, so the server returns the error result itself, with the CLI text. For a tool call, the setting `BIODBCORE_MAX_BYTES` (default 2 GB) is a ceiling: `max_bytes` can only lower the limit, and the refusal says that only the user can raise it. A model must not raise its own limit; a person who types `--max_bytes` can. Alternative: background jobs with a status call. Rejected for version 1: more state, and resume already covers a lost call.

### D8. Plugin seam: Python entry points

Two entry point groups, `biodbcore.sources` and `biodbcore.tools`. The built-in sources register the same way. A plugin that fails to load gives a warning on stderr, and the rest still works. Alternative: a plugin folder scan. Rejected: entry points need no file scan and work with pip and conda.

### D9. Licence: MIT (proposed until the owner confirms)

The owner was offered MIT with the approval to build and did not object. Until the owner confirms it, MIT is proposed, and the licence change is one commit of its own that can be dropped (task 1.14).

- **MIT (proposed):** anyone can use, change and include the code, also in closed tools, if they keep the copyright notice. The published conda package already says MIT. ToolUniverse (Apache-2.0) can include MIT code.
- **GPL-3.0 (today's file):** anyone who ships a changed copy must publish its source under GPL-3.0. Closed tools cannot include it. ToolUniverse cannot include the code in its own repository. A separate plugin package is still possible.
- **Apache-2.0:** like MIT, with an explicit patent grant. Same licence as ToolUniverse.

All commits have one author email, so the owner can change the licence alone.

### D10. Publish on a version tag

The three publish workflows (Docker Hub, conda, PyPI) run tests first and publish only on a tag `v*`. Old Docker tags, conda versions and PyPI versions are never deleted. The conda and PyPI workflows can also be started by hand from master for a tag that exists, so an upload that failed before any file reached the index can be repeated without a move of the tag and without a second Docker publish. PyPI uses trusted publishing (OIDC) from `pypi-publish.yml` and the environment `pypi`: no token is stored, and only the upload job can get the OIDC token. PyPI never accepts a file name again, so a version with one uploaded file is fixed; a mistake or a half-done upload needs a new version. Alternative: keep publishing on each push. Rejected: a half-done milestone would reach users.

### D11. Python 3.11 to 3.14

`mcp` 2.x needs 3.11. 3.10 is past its end of life. Removing pyarrow makes 3.14 possible.

### D12. BLAST+ is external

BLAST+ is found on `PATH`. The Docker image installs it. pip (PyPI) and conda do not, because many users only download. BLAST+ is not on PyPI. The error message gives `conda install -c bioconda blast`.

### D13. ToolUniverse: a plugin entry point in this package

ToolUniverse 1.6.4 and its `main` branch (code read on 2026-12-30) load pip packages that declare an entry point in the group `tooluniverse.plugins`. ToolUniverse imports each `.py` file of the named package, so `@register_tool` runs, and loads the tool configs from its `data/*.json` files. Its tool guide (`skills/tooluniverse-custom-tool`) names this "Option B, plugin package".

Decision: this package declares the entry point `biodbcore = "biodbcore.tooluniverse"`. That package holds only the tool module and `data/biodbcore_tools.json`. The extra `tooluniverse` adds `tooluniverse>=1.6.4,<2`. Without the extra, nothing imports ToolUniverse, and nothing loads the entry point. The prototype proved a `@register_tool` class that calls the same functions, in a workspace file. The MCP server and the plugin call the same functions in `biodbcore.toolset`, which also holds the descriptions and cuts source text to 200 characters. The plugin passes on only the arguments in its JSON config. ToolUniverse 1.6.4 is also its latest release (PyPI, 2026-12-30); the plugin checks also passed against its `main` branch on that day.

| Option | What it needs | Tests | Licence | Dependencies | Verdict |
|---|---|---|---|---|---|
| Workspace file (`.tooluniverse/tools/` with a `.py` and a JSON file) | each user copies the files into their workspace | only by copying the files into a test workspace | ours | the user installs both packages | rejected: no version, no install, each user copies by hand |
| Plugin entry point in this package, extra `tooluniverse` (recommended) | the entry point, `biodbcore.tooluniverse` with `BaseTool` classes and a JSON config, the extra | our CI: with ToolUniverse 1.6.4 and its latest release, and without ToolUniverse (tasks 2.6 to 2.8) | ours (MIT), ToolUniverse stays Apache-2.0, no code is copied | `tooluniverse` only in the extra. It needs `mcp>=1.29,<3`, which fits our `mcp` 2.x | chosen: one release, tested in our CI, no change in ToolUniverse |
| Separate pip package `biodbcore-tooluniverse` | the same entry point in a second package with its own release | the same tests in a second CI | ours | depends on `biodbcore` and `tooluniverse` | rejected: two versions to keep in step for no gain. `register_tool_configs` is for ToolUniverse's own sub-packages, the entry point loads the JSON configs |
| Contribution to the ToolUniverse repository | a tool file in `src/tooluniverse/`, a JSON file in `src/tooluniverse/data/`, unit tests in `tests/unit/` above 90 % coverage, an example in `examples/`, their pre-commit checks, a pull request | their test suite and pre-commit hooks | the contributed code goes in under Apache-2.0. MIT allows that | ToolUniverse would depend on `biodbcore` or copy the calls | last step, task 6.1, only with the owner's go and wording |

### D14. BLAST program from both sequence types

The plan named `blastp` and `blastn` only. A protein against a genome and DNA against proteins are common questions, and BLAST+ answers them with `tblastn` and `blastx` without a new argument. Decision: the program comes from the types of the query and the database. A refusal ("protein query against a DNA database") was the other option: it is simpler, but it sends the user to BLAST+ by hand for the same answer. The type of a FASTA file comes from its first 100,000 sequence letters.

### D15. A query file for the AI tools

With only `sequence`, a model that knows an accession types its sequence from memory. In a Claude Code session with Haiku 5.5, P00330 came back with one wrong residue: the self-hit was 99.7 %, and every other identity moved, without a sign of the error. Decision: `blast_local` also takes `query`, a FASTA file with one sequence below the data folder, plain or gzip, with the path rules of `database`. The descriptions tell the model to fetch a known accession and pass the path, and to use `sequence` only for letters that the user gave. The result names the query (`query`: the file relative to the data folder, or `sequence`; `query_id`: the first word of the FASTA header) and `query_letters`, so a reader sees what was searched. A query file is read up to 1 MB: one sequence of 100,000 letters is about 102 kB. The CLI `--query` reads gzip with the same code.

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

(stderr) Checksum mismatch for SRR123_1.fastq.gz: expected 36052d14..., got 9f1c0a2b.... The partial file is deleted.

$ biodbcore blast --query q.fa --database yeast.fa
(stderr) BLAST+ is not installed. Install it with: conda install -c bioconda blast

$ biodbcore blast --query P00330.fasta --database reviewed-559292.fasta.gz --max_hits 3
(stderr) Building the BLAST database of reviewed-559292.fasta.gz.
blastp: 348 letters against reviewed-559292.fasta.gz, 3 hits
SUBJECT               IDENTITY  LENGTH  QUERY  SUBJECT_RANGE  STRAND  EVALUE
sp|P00330|ADH1_YEAST  100.0     348     1-348  1-348                  0
sp|P00331|ADH2_YEAST  93.1      348     1-348  1-348                  0
sp|P07246|ADH3_YEAST  79.5      347     2-348  29-375                 0
```

The sizes and checksums in these mocks are illustrations, not measured values, except the ones named in the specs.

MCP tool descriptions (model input):

| Tool | Description |
|---|---|
| `find_data` | Find biological data files (genome, reads, variants, protein, structure) for an organism or an accession. Returns items with source, size, format and checksum. Downloads nothing. |
| `fetch_data` | Download the files of one item from find_data into the data folder. Resumes partial files that have an MD5 from the source, and checks checksums. Refuses files above max_bytes. Returns paths, not file content. |
| `blast_local` | Run local BLAST+ for one sequence against a FASTA file in the data folder. Returns the top hits. For a known accession or a downloaded file, fetch the file first and pass its path as query. Use sequence only for letters that the user gave. Never write a sequence from memory. |
| `list_sources` | List the data sources and tools that are installed, with the kinds each one serves. |

Arguments: `find_data(kind, organism, taxonomy_id, accession, filters, max_results=10)`, with one of `organism`, `taxonomy_id` or `accession`, and `kind` with `organism` or `taxonomy_id`. `fetch_data(item, subfolder, max_bytes)`. `blast_local(database, query, sequence, max_hits=10, evalue=1e-5)`, with exactly one of `query` and `sequence` (D15). `list_sources()`.

Text from a source (study titles, descriptions) goes to the model as data, cut to 200 characters. The kinds in the `find_data` description are only those installed.

ToolUniverse tools (model input): `BioDbCoRe_find_data`, `BioDbCoRe_fetch_data`, `BioDbCoRe_list_sources` and `BioDbCoRe_blast_local`, with the same descriptions and arguments as the MCP tools. One config in `data/biodbcore_tools.json`:

```json
{
  "name": "BioDbCoRe_find_data",
  "type": "BioDbCoReFindData",
  "description": "Find biological data files (genome, reads, variants, protein, structure) for an organism or an accession. Returns items with source, size, format and checksum. Downloads nothing.",
  "parameter": {
    "type": "object",
    "properties": {
      "kind": {"type": ["string", "null"], "description": "genome, reads, variants, protein or structure. Needed with organism or taxonomy_id. Structures are found by accession only."},
      "organism": {"type": ["string", "null"], "description": "Scientific name, for example Saccharomyces cerevisiae"},
      "taxonomy_id": {"type": ["integer", "null"], "description": "NCBI taxonomy id"},
      "accession": {"type": ["string", "null"], "description": "GCF_, GCA_, SRR, ERR, DRR, ERZ, PRJEB, PRJNA or PRJDB accession, UniProt accession such as P00330, reviewed-<taxonomy id> for all reviewed proteins of a taxon, AlphaFold id such as AF-P00330-F1, or PDB id such as 4W6Z. Accessions are upper case"},
      "filters": {"type": ["object", "null"], "description": "Read filters, only for kind reads with organism or taxonomy_id: include_subtaxa (true or false), instrument_platform (text, for example ILLUMINA), library_strategy (text, for example WGS), minimum_coverage and maximum_coverage (numbers, need genome_size_ungapped), genome_size_ungapped (whole number of bases). Other names are refused."},
      "max_results": {"type": ["integer", "null"], "description": "Most items to return, 1 to 100, default 10"}
    },
    "required": []
  }
}
```

A result is `{"status": "success", "data": {"items": [...], "total": 1}}` or `{"error": "No variants found for Escherichia coli (562) in ena-variants."}`.

## Risks / Trade-offs

- [ENA or NCBI changes a field or a path, as the trailing `/` did] → Unit tests use saved answers. A live smoke test in Docker runs before each release (task 1.12).
- [A full reads search is large for big organisms] → `/count` first and the 500,000-row stop.
- [An MCP client times out on a large file] → Resume on the next call. The size limit keeps default calls small.
- [AlphaFold blocks the client name] → A live test checks `biodbcore/<version>`.
- [Rate limit per process only] → Two processes can exceed a limit. Accepted for version 1.

## Release Plan

1. Tag `v1.0.0` after milestone 4: the four milestones ship together in this one release. The workflows test, then publish to anaconda.org and Docker Hub. PyPI publishing comes after 1.0.0 (task 7), from the first tag whose code has the PyPI metadata.
2. Each later version gets its own tag.
3. Rollback: publish a fixed version. Old tags and versions stay, so users can pin one.
4. The contribution to the ToolUniverse repository comes after 1.0.0, only with the owner's go and wording (task 6.1).

## Not proven

- ⚠️ Strain ids other than 559292 with Datasets `reference_only`: one id tested.
- ⚠️ AlphaFold `x-goog-hash` as a file MD5: not compared, so version 1 does not use it.
- ⚠️ A UniProt stream that stops early but ends as valid gzip: the gzip test passes. The live test compares the number of sequences with the UniProt count for one organism only.
- ⚠️ More than 1,000 RCSB entries for one UniProt accession: `find` lists the newest 1,000 and gives the full total.
- A PDB id in lower case: refused as an unknown accession, with the upper-case form as a hint. Only upper case is accepted.
- ⚠️ The FTP file name pattern `<accession>_<name>_genomic.fna.gz` for every assembly: checked for GCF_000146045.2 only.
- ⚠️ Claude Code and Claude Desktop as MCP clients: not run. The official MCP Python SDK client ran over stdio.
- 💡 Windows: no POSIX-only call is planned, but nothing runs on Windows.

## Improvements (not needed for version 1)

- Move eukavarizer to `find` and `fetch`.
- Genome size for the coverage filter looked up from the reference genome.
- Ensembl and ClinVar VCF files. EVA release VCF files.
- Online NCBI BLAST with the contact email setting.
- A shared rate limit across processes.
- A Docker image that runs as a non-root user.
- A `pyproject.toml` in place of `setup.py`.
- Python 3.15 in the test matrix, after its CI job passes.
