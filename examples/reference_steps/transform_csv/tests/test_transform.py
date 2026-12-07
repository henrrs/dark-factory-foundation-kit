from src.transformations.normalizer import normalize_csv


def test_csv_normalization():
    content, count = normalize_csv(b"name,city\nAda,london\n", "city")
    assert count == 1
    assert content == b"name,city\nAda,LONDON\n"
