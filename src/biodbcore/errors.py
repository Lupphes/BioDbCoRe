class BioDbCoReError(Exception):
    exit_code = 1


class UsageError(BioDbCoReError):
    exit_code = 2


class FetchError(BioDbCoReError):
    exit_code = 1


class SourceError(BioDbCoReError):
    exit_code = 1
