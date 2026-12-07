import csv
from io import StringIO
from attrs import define


@define(frozen=True, slots=True)
class CsvNormalizer:
    uppercase_column: str = ""

    def apply(self, row):
        normalized = {key.strip(): value.strip() for key, value in row.items()}
        if self.uppercase_column and self.uppercase_column in normalized:
            normalized[self.uppercase_column] = normalized[self.uppercase_column].upper()
        return normalized


def normalize_csv(source: bytes, uppercase_column: str):
    text = source.decode("utf-8")
    reader = csv.DictReader(StringIO(text, newline=""), strict=True)
    if not reader.fieldnames:
        raise ValueError("CSV header is required")
    normalizer = CsvNormalizer(uppercase_column)
    rows = [normalizer.apply(row) for row in reader]
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=[name.strip() for name in reader.fieldnames], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode("utf-8"), len(rows)
