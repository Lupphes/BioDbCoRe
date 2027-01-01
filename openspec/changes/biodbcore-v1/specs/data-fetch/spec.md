# Spec Delta

## Purpose

Downloads the files of one item into the data folder so that a file at its final path is always complete and checked, and records where it came from.

## ADDED Requirements

### Requirement: Size limit before download
Fetch SHALL refuse an item whose known total size is above the size limit (default 2 GB, setting `BIODBCORE_MAX_BYTES`, flag `--max_bytes`) before it downloads a byte, and SHALL stop a download of unknown size when it passes the limit.

#### Scenario: Large run refused
- **WHEN** the user fetches an item of 41.2 GB with the default limit
- **THEN** no file is written and the message shows the size and the `--max_bytes` flag

#### Scenario: Unknown size passes the limit
- **WHEN** a file without a known size passes the limit during download
- **THEN** the download stops, the partial file is deleted and the fetch fails

### Requirement: The setting is a ceiling for AI clients
For a fetch through the MCP tools or the ToolUniverse tools, the size limit SHALL be the lower of the `max_bytes` argument and the setting `BIODBCORE_MAX_BYTES` (default 2 GB), also while a file of unknown size downloads. The refusal SHALL say that only the user can raise the limit with `BIODBCORE_MAX_BYTES`, and SHALL NOT name `--max_bytes`. The CLI flag `--max_bytes` MAY go above the setting.

#### Scenario: A model asks for more
- **WHEN** `BIODBCORE_MAX_BYTES` is 1 kB and `fetch_data` asks for an item of 3.6 kB with `max_bytes` 1GB
- **THEN** nothing is written and the error ends with `The limit is 1 kB.` and `Only the user can raise the limit, with the setting BIODBCORE_MAX_BYTES.`

#### Scenario: Unknown size through a tool
- **WHEN** a file without a known size passes the setting during a `fetch_data` call with a higher `max_bytes`
- **THEN** the download stops, the partial file is deleted and the error names `BIODBCORE_MAX_BYTES`

#### Scenario: A person asks for more
- **WHEN** `BIODBCORE_MAX_BYTES` is 5 kB and the user runs `biodbcore fetch` with `--max_bytes 20kB` for an item of 10 kB
- **THEN** the item downloads

### Requirement: Only complete files reach the final path
Fetch SHALL write to `<file>.part` and rename it to the final name only after the checks pass.

#### Scenario: Interrupted download
- **WHEN** the process is killed during a download
- **THEN** no file exists at the final path and the `.part` file holds the bytes received

### Requirement: Resume a partial file
Fetch SHALL continue a `.part` file with an HTTP range request only when the source gives an MD5 for the file, and SHALL start again from byte 0 when the source does not answer with HTTP 206. Without an MD5 from the source, fetch SHALL start the file again from byte 0 on each try and on each new call, because nothing proves that the bytes of the `.part` file come from the same revision.

#### Scenario: Resume after kill
- **WHEN** a fetch is killed and the same fetch runs again
- **THEN** the download continues from the size of the `.part` file and the final MD5 matches the source

#### Scenario: No MD5 from the source
- **WHEN** a `.part` file of a file without an MD5 from the source is left from an earlier call, or a connection drops during the download
- **THEN** fetch asks for the whole file again without a range, and never joins bytes of two answers

#### Scenario: Source without resume
- **WHEN** the source answers a range request with HTTP 200
- **THEN** fetch writes the file again from byte 0

### Requirement: Check each file
Fetch SHALL compare the MD5 when the source gives one, the size when the source gives it, and test gzip files when no MD5 exists. A failed check SHALL delete the `.part` file and fail the fetch.

#### Scenario: Checksum mismatch
- **WHEN** the downloaded bytes do not match the source MD5
- **THEN** the `.part` file is deleted, no final file exists, and the message shows the expected and the actual MD5

#### Scenario: Source without checksum
- **WHEN** the source gives no MD5 for a `.gz` file
- **THEN** fetch tests the gzip stream and the record says `check: gzip`

### Requirement: Source record per file
Fetch SHALL write `<file>.biodbcore.json` next to each data file with the item, source, accession, URL, bytes, expected and actual MD5, the check done, the UTC time, the BioDbCoRe version and the query.

#### Scenario: Record after fetch
- **WHEN** a fetch of `ena-variants:ERZ290008` succeeds
- **THEN** the record holds `md5_expected` and `md5_actual` with the same value and `check: md5`

### Requirement: Repeat fetch does not download again
Fetch SHALL skip a file whose record and size match and whose MD5 still matches the source, or the MD5 in the record when the source gives none. A record without an MD5 proves nothing: when neither the source nor the record gives an MD5, fetch SHALL download the file again. Fetch SHALL download a changed file again with a message that names it. A final file without a matching record, also one whose recorded address differs from the address of the source, SHALL be used only when the source gives an MD5 and the file matches it; an equal size is no evidence.

#### Scenario: Second fetch
- **WHEN** the same fetch runs twice
- **THEN** the second run sends no data request and reports the file as already present

#### Scenario: Damaged present file
- **WHEN** 4 bytes of a fetched file change and its size stays the same
- **THEN** the next fetch prints `<file> changed on disk: its MD5 is not <md5>. Downloading it again.` and downloads it again

#### Scenario: Damaged present file above the limit
- **WHEN** a fetched file changed on disk and its size is above the size limit
- **THEN** the next fetch refuses it before the first byte, as for a new file

#### Scenario: New address without an MD5
- **WHEN** the source moves a file without an MD5 to a new address and the file on disk has the same size
- **THEN** fetch downloads the file from the new address

#### Scenario: File without a record
- **WHEN** a final file exists without a record and its MD5 does not match the source
- **THEN** fetch downloads it again

### Requirement: One place per file
Fetch SHALL refuse an item, as a source error and before the first request for a file, when two of its file names are equal, also without regard to letter case. Fetch SHALL also refuse a file whose own name ends, without regard to letter case, in `.part`, `.lock`, `.biodbcore.json` or `.biodbcore.json.tmp`.

#### Scenario: A file name that ends like a companion file
- **WHEN** an item lists the single file `report.part`
- **THEN** fetch fails with "ends like a file that BioDbCoRe keeps beside a download" and sends no request for a file

#### Scenario: Two files with one name
- **WHEN** an item lists `a/x.vcf` and `b/x.vcf`
- **THEN** fetch fails with "take the same place in the data folder" and sends no request for a file

### Requirement: No downloads into a BLAST database folder
Fetch SHALL refuse, as a usage error and before the first request, a target folder that is or lies in a folder whose name ends in `.blastdb`, without regard to letter case. This holds for the CLI `--outdir` and for the subfolder of `fetch_data` and `BioDbCoRe_fetch_data`.

#### Scenario: Subfolder in a database folder
- **WHEN** `fetch_data` is called with the subfolder `genome.fna.gz.blastdb`
- **THEN** the call fails with "is in a BLAST database folder (*.blastdb)" and sends no request

### Requirement: One writer per file
Fetch SHALL hold a lock on each `.part` file, and a second fetch of the same file SHALL fail at once with "already downloading".

#### Scenario: Two fetches at once
- **WHEN** two processes fetch the same file at the same time
- **THEN** one downloads it and the other fails with "already downloading"

### Requirement: Polite requests
Every request SHALL have a connect timeout of 10 s and a read timeout of 60 s, use the client name `biodbcore/<version>`, stay under the published rate limit of its host, and retry HTTP 429, HTTP 5xx and timeouts at most 3 times.

#### Scenario: Rate limited
- **WHEN** a source answers HTTP 429 with `Retry-After: 2`
- **THEN** the request waits 2 s and tries again

#### Scenario: No personal data
- **WHEN** any request is sent
- **THEN** it holds no user name or email address, and holds `NCBI_API_KEY` only over https to NCBI hosts when the user sets it

### Requirement: Addresses stay on the hosts of the source
A file address from a built-in source SHALL be https on a host of that source. A redirect SHALL go only to https on a known host (NCBI, EBI, RCSB, UniProt) or stay on the origin of the request, at most 5 times. An item accession SHALL be one that its source accepts, and a file name SHALL be one safe name of at most 200 characters, so that the final path stays in the data folder. A source answer that breaks these rules, or that BioDbCoRe cannot read, SHALL give a source error that names the source.

#### Scenario: Redirect to another host
- **WHEN** a request is redirected to `https://example.org/x`
- **THEN** the redirect is not followed and the request fails with a source error

#### Scenario: Item that is not an accession of its source
- **WHEN** the user fetches `ncbi-genomes:../../taxonomy/taxon/4932#`
- **THEN** the fetch is refused, exit 2, before any request

#### Scenario: File name with a path
- **WHEN** a source gives the file name `../x.fa`
- **THEN** the fetch fails with a source error and writes nothing
