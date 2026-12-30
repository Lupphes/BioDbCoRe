# Tasks

All checks run in Docker with only the repository mounted, through `script/test` (task 1.1). "Unit" means tests with saved HTTP answers and a local test server, without network. "Live" means `script/test --live`, which calls the real sources and runs before each release, not in CI.

## 1. Milestone 1: repair today's tool (release 0.2.0)

- [ ] 1.1 Add `tests/`, pytest, a local HTTP test server fixture and `script/test` that runs pytest in a `python:3.12-slim` container with the repository mounted read-only and no home folder. Verify: `script/test` runs one empty test and passes.
- [ ] 1.2 Add the shared HTTP client and downloader (design D5): `.part` file, range resume, restart on HTTP 200, MD5, size and gzip checks, rename after the checks, `filelock` lock, timeouts, retries for 429, 5xx and timeouts, a per-host rate limit, client name `biodbcore/<version>`, `NCBI_API_KEY` only for NCBI hosts. A final file without a record is checked before use. Verify: unit tests kill a download with SIGKILL and resume it to the right MD5, refuse a wrong MD5 and delete the `.part`, restart on HTTP 200, wait for `Retry-After`, fail the second of two parallel downloads with "already downloading", show that no request holds an email address, and find no email address in the package source outside its metadata.
- [ ] 1.3 Replace the assembly summary file with the Datasets search and the FTP file (design D3). Remove pandas, numpy and pyarrow. Several references: take the lowest accession and name the others on stderr. No reference: exit 1. Verify: unit tests with saved answers for 4932, 573 (GCF_000240185.1), 562 (two references) and a taxon without a reference. Sizes are JSON integers.
- [ ] 1.4 Change the ENA reads search to the full ranked search (design D4) with `/count`, `limit=0`, the 500,000-row stop, https URLs, `fastq_bytes` and `fastq_md5`. Verify: unit tests show the same first run for three shuffled copies of one saved answer, the stop above 500,000, and https URLs.
- [ ] 1.5 Validate `--instrument_platform` and `--library_strategy` against ENA's controlled vocabulary, saved in the package, and map the five short platform names. Remove `--assembly_quality` with a clear error. Remove the unused constants. Verify: unit tests for `pacbio` to `PACBIO_SMRT`, `hiseq` refused with the valid list, and `--assembly_quality` exit 2.
- [ ] 1.6 Set exit codes in the legacy command: 0 for success and for nothing found, 1 for a failed download, 2 for an invalid option. Coverage filter without a genome size: exit 2 with a message that names `--genome_size_ungapped`. Verify: unit tests for each exit code.
- [ ] 1.7 Write `<mode>_results.json` for `refseq`, `ena` and `both`, through a temporary file and a rename. Keep the 0.1.3 keys, add `failed`, list only this run's files in `all_files_flat`. Verify: unit tests read the three files and compare the keys with 0.1.3.
- [ ] 1.8 Move every message to stderr through `logging`, keep progress bars on stderr, and print the total size before a legacy download. Verify: a unit test runs each mode and finds stdout empty, and stderr shows the size before the first data request.
- [ ] 1.9 Keep `from biodbcore import Pipeline` with its 0.1.3 arguments on the repaired code. Verify: a unit test calls `Pipeline(...).run()` for `refseq` and gets the three keys.
- [ ] 1.10 Add live smoke tests: yeast reference genome with the NCBI MD5, taxon 573 gives GCF_000240185.1, one small ENA run with its MD5. Verify: `script/test --live` passes.
- [ ] 1.11 Make `LICENSE`, `setup.py` and `conda/meta.yaml` name the licence the owner chooses (design D10). Verify: a unit test compares the three files.
- [ ] 1.12 Set `python_requires=">=3.11"`, list only the remaining dependencies with lower bounds in `setup.py`, remove `requirements.txt` and `environment.yml`, update `conda/meta.yaml` to Python 3.11 to 3.14 and the new dependencies, set the version to 0.2.0, and base the Dockerfile on `python:3.12-slim` without an ENTRYPOINT. Verify: `pip install .` works on 3.11, 3.12, 3.13 and 3.14 in Docker, fails on 3.10, and `docker run --rm <image> biodbcore --help` shows the legacy options.
- [ ] 1.13 Change both workflows: a test job on Python 3.11 to 3.14 for each push and pull request, and publishing only for a tag `v*` after the tests pass. Verify: `actionlint` passes in Docker, and the workflow files have no publish step without the tag condition.
- [ ] 1.14 Write the README: install, the legacy command with an example, exit codes, the breaking changes, and the note that old `assembly_summary_refseq.*` files can be deleted. Verify: each command in the README runs as written in Docker.

## 2. Milestone 2: find and fetch (release 0.3.0)

- [ ] 2.1 Add the core types `Kind`, `Item`, `RemoteFile`, `Source` and `Tool`, and the registry that loads the entry point groups `biodbcore.sources` and `biodbcore.tools`, with a warning for a plugin that fails. Verify: unit tests install a test plugin package in the container and see it listed, see it absent after uninstall, and see a warning and working built-in sources for a plugin that raises on import.
- [ ] 2.2 Write the source record `<file>.biodbcore.json` (design D6) through a temporary file and a rename, and skip a file whose record and size match. Verify: unit tests check the record fields after a fetch and show no data request on a second fetch.
- [ ] 2.3 Resolve an organism name to a taxonomy id with Datasets (one match, several matches, none), and route an accession to a source by its pattern. Verify: unit tests with saved answers for "Saccharomyces cerevisiae", a name with several taxa, an unknown name, and one accession of each pattern.
- [ ] 2.4 Move the genome code of task 1.3 behind `Source` as `ncbi-genomes`, with other assemblies when no reference exists. Verify: the task 1.3 tests pass through `find`, and a unit test shows the list without a reference.
- [ ] 2.5 Move the reads code of tasks 1.4 and 1.5 behind `Source` as `ena-reads`, with `--include_subtaxa`. Verify: the task 1.4 and 1.5 tests pass through `find`, and a unit test shows `tax_tree(4932)` with the flag.
- [ ] 2.6 Add the `ena-variants` source: analyses of type `SEQUENCE_VARIATION` under `tax_tree`, ERZ and PRJEB accessions, VCF and BCF files with their index files. Verify: unit tests with saved answers for 4932, 562 (zero items) and PRJEB13488. Live: fetch ERZ290008, 3,539 bytes, MD5 matches ENA.
- [ ] 2.7 Add the core `find()` and `fetch()`: preview, `max_results` with the total count, a stable order, the size limit before download and during a download of unknown size, the "nothing found" message, a warning for a failed source, the settings `BIODBCORE_DATA_DIR` and `BIODBCORE_MAX_BYTES`, the error without a data folder, and the layout `<outdir>/<kind>/<accession>/<file>`. Verify: unit tests for each case in the cases table that these functions handle, with the texts from the mocks.
- [ ] 2.8 Add the CLI commands `find`, `fetch` and `sources` with text and `--json` output. Make the legacy command call the core and print the deprecation line. Verify: unit tests compare the output with the mocks in `design.md`, and the task 1.6 to 1.9 tests still pass.
- [ ] 2.9 Add a unit test that imports the core in Python, calls `find` for ERZ290008, and finds stdout empty. Verify: the test passes.
- [ ] 2.10 Extend the README with `find` and `fetch` for each kind, the data folder, the size limit and the source record. Add live smoke tests for name resolution and for 562 without VCF files. Verify: the README commands run as written in Docker and `script/test --live` passes.

## 3. Milestone 3: MCP server (release 0.4.0)

- [ ] 3.1 Add `mcp` 2.x and `biodbcore serve`, an `MCPServer` over stdio, with logs on stderr. Verify: a stdio test in Docker sends `initialize`, `tools/list` and `find_data`, and every stdout line parses as JSON-RPC.
- [ ] 3.2 Add the tools `find_data`, `fetch_data` and `list_sources` with the descriptions from `design.md`. Verify: an in-memory client test compares the tool names and descriptions.
- [ ] 3.3 Shape the results: items, paths, sizes, checks and records only, source text cut to 200 characters, writes only below the data folder, errors with the CLI texts. Verify: in-memory client tests for a fetch result without file content, a refused `../outside`, and the size limit error.
- [ ] 3.4 Send progress notifications from `fetch_data`, and resume after a cancelled call. Verify: an in-memory client test cancels a fetch from the local test server and resumes it on the second call.
- [ ] 3.5 Document the server setup for Claude Code and Claude Desktop, with pip and with Docker (`docker run -i --rm -v <folder>:/data ... biodbcore serve`). Verify: the documented Docker command answers `tools/list` in the stdio test.

## 4. Milestone 4: proteins and structures (release 0.5.0)

- [ ] 4.1 Add the `uniprot` source: FASTA by accession, and the reviewed proteins of an organism as one FASTA item with the count. Verify: unit tests with saved answers. Live: P00330 has 348 residues.
- [ ] 4.2 Add the `alphafold` source by UniProt accession, with gzip transfer for resume and no source checksum. Verify: unit tests with saved answers. Live: AF-P00330-F1 downloads with the `biodbcore/<version>` client name.
- [ ] 4.3 Add the `rcsb` source: entries for a UniProt accession and files by PDB id as `.cif.gz`. Verify: unit tests with saved answers. Live: P00330 lists 4W6Z, and `4W6Z.cif.gz` passes the gzip test.
- [ ] 4.4 Add the kinds `protein` and `structure` to `find`, `fetch`, `find_data` and `fetch_data`, and to the README. Verify: CLI and in-memory MCP tests for both kinds, and the README commands run as written.

## 5. Milestone 5: local BLAST+ (release 1.0.0)

- [ ] 5.1 Add the `blast-local` tool: find BLAST+ on `PATH`, detect the sequence type, build the database in a temporary folder and rename it, lock it, and reuse it when the FASTA size and modification time match. Verify: unit tests in a container with BLAST+ show one `makeblastdb` run for two searches, and the install message without BLAST+.
- [ ] 5.2 Run `blastp` or `blastn` with tabular output and return the top hits (default 10, e-value 1e-5). Verify: unit tests with small FASTA files in `tests/data/`: a protein hit, a DNA hit at the right positions, and zero hits for a shuffled sequence.
- [ ] 5.3 Add `biodbcore blast` and the MCP tool `blast_local`, which accepts only FASTA files below the data folder and sequences up to 100,000 letters. Verify: CLI tests, and in-memory MCP tests for a hit, a refused path and a refused long sequence.
- [ ] 5.4 Install `ncbi-blast+` in the Docker image and record the image size in the README. Set the version to 1.0.0. Verify: `docker run --rm <image> blastp -version` prints a version.
- [ ] 5.5 Document BLAST in the README for CLI and MCP. Verify: the README commands run as written in Docker.

## 6. Release check for version 1

- [ ] 6.1 Build the 1.0.0 Docker image and run, in one container: the legacy `refseq` command for 4932, `find` and `fetch` for ERZ290008, `find` for variants of 562, an MCP stdio session with `find_data` and `fetch_data`, and `blast` for P00330 against the fetched reviewed yeast proteins. Verify: each step gives the result in its spec, and every fetched file has a record with a passed check.
