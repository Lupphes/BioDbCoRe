from ..accessions import GENOME, matches, refuse_unless_accepted
from ..errors import SourceError
from ..http import NCBI_DOMAIN, address_allowed, hosts_for, json_body
from ..model import Item, Kind, RemoteFile, SourceAnswer
from ..organism import DATASETS

LEVELS = {"Complete Genome": 0, "Chromosome": 1, "Scaffold": 2, "Contig": 3}
PAGE_SIZE = 1000


class Unusable(SourceError):
    pass


class NcbiGenomes:
    name = "ncbi-genomes"
    kind = Kind.GENOME

    def __init__(self, api=DATASETS):
        self.api = api
        self.hosts = hosts_for([NCBI_DOMAIN], api)

    def accepts(self, accession):
        return matches(GENOME, accession)

    def find(self, query, client, limit):
        refuse_unless_accepted(self, query.accession)
        if query.accession:
            reports, _ = self._reports(client, f"genome/accession/{query.accession}/dataset_report", {})
            items = [self._item(client, r, _is_reference(r)) for r in reports[:1]]
            return SourceAnswer(items, len(items))
        taxon = query.organism.taxonomy_id
        path = f"genome/taxon/{taxon}/dataset_report"
        references, total = self._reports(client, path, {"filters.reference_only": "true"})
        if references:
            ranked = sorted(references, key=lambda r: r["accession"])
            return self._answer(client, ranked, total, limit, True, [], query.organism)
        others, total = self._reports(client, path, {})
        if not others:
            return SourceAnswer([], 0)
        ranked = sorted(others, key=lambda r: (LEVELS.get(r["assembly_info"].get("assembly_level"), 9), r["accession"]))
        notes = [f"No reference genome for {query.organism}. Other assemblies follow."]
        return self._answer(client, ranked, total, limit, False, notes, query.organism)

    def _answer(self, client, ranked, total, limit, reference, notes, organism):
        items, left_out = [], []
        for report in ranked:
            if len(items) == limit:
                break
            try:
                items.append(self._item(client, report, reference))
            except Unusable as error:
                left_out.append(f"{report['accession']} is left out: {error}")
        if not items:
            raise SourceError(f"No usable assembly for {organism}. " + " ".join(left_out))
        notes += left_out
        if total > len(ranked):
            notes.append(f"Ranked the first {len(ranked):,} of {total:,} assemblies.")
        return SourceAnswer(items, total, notes)

    def _reports(self, client, path, params):
        response = client.get(f"{self.api}/{path}", params=params | {"page_size": PAGE_SIZE})
        if response.status_code != 200:
            raise SourceError(f"NCBI Datasets answered HTTP {response.status_code} for {path}.")
        answer = json_body(response, "NCBI Datasets", path)
        reports = answer.get("reports", [])
        total = max(answer.get("total_count", 0), len(reports))
        if total and not reports:
            raise SourceError(f"NCBI Datasets counts {total:,} assemblies for {path} but lists none.")
        return reports, total

    def _item(self, client, report, reference=False):
        accession = report["accession"]
        folder = self._ftp_folder(client, accession)
        base = folder.rstrip("/").rsplit("/", 1)[-1]
        if not (address_allowed(folder, self.hosts) and base.startswith(f"{accession}_")):
            raise SourceError(f"NCBI Datasets gave the folder {folder[:200]} for {accession}, which is not an NCBI folder of {accession}.")
        name = base + "_genomic.fna.gz"
        md5 = self._md5(client, folder, name)
        if md5 is None:
            raise Unusable(f"The NCBI folder of {accession} gives no MD5 for {name}.")
        size = self._size(client, folder + name)
        file = RemoteFile(url=folder + name, name=name, bytes=size, md5=md5, format="fna.gz")
        info, stats = report["assembly_info"], report.get("assembly_stats", {})
        details = {
            "organism": report["organism"].get("organism_name"),
            "taxonomy_id": report["organism"].get("tax_id"),
            "assembly_name": info.get("assembly_name"),
            "assembly_level": info.get("assembly_level"),
            "genome_size": _integer(stats.get("total_sequence_length")),
            "genome_size_ungapped": _integer(stats.get("total_ungapped_length")),
        }
        title = details["organism"] or accession
        return Item(self.name, accession, self.kind, title, (file,), reference, info.get("assembly_name", ""), details)

    def _ftp_folder(self, client, accession):
        response = client.get(f"{self.api}/genome/accession/{accession}/links")
        if response.status_code != 200:
            raise Unusable(f"NCBI Datasets answered HTTP {response.status_code} for the links of {accession}.")
        for link in json_body(response, "NCBI Datasets", f"the links of {accession}").get("assembly_links", []):
            if link.get("assembly_link_type") == "FTP_LINK":
                return link["resource_link"].rstrip("/") + "/"
        raise Unusable(f"NCBI Datasets gives no FTP folder for {accession}.")

    def _md5(self, client, folder, name):
        response = client.get(folder + "md5checksums.txt")
        if response.status_code != 200:
            return None
        response.encoding = "utf-8"
        for line in response.text.split("\n"):
            digest, _, path = line.strip().partition("  ")
            if path.removeprefix("./") == name:
                return digest
        return None

    def _size(self, client, url):
        response = client.head(url)
        length = response.headers.get("Content-Length")
        return int(length) if response.status_code == 200 and length and length.isdigit() else None


def _is_reference(report):
    return report.get("assembly_info", {}).get("refseq_category") == "reference genome"


def _integer(value):
    return int(value) if value is not None else None
