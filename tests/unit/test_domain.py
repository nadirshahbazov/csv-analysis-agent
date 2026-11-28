import pytest

from csv_analysis_agent.errors import AppError
from csv_analysis_agent.ingestion import import_dataset


def test_quoted_crlf_counts_both_characters_toward_field_limit():
    with pytest.raises(AppError) as raised:
        import_dataset(b'column\n"' + b"\r\n" * 8193 + b'"\n', "quoted.csv")
    assert raised.value.code == "input_limit"


def test_ambiguous_date_proposal_leaves_original_text_for_review():
    dataset = import_dataset(b"day\n01/02/2026\n", "dates.csv")
    assert dataset.profile()["columns"][0]["proposed_type"] == "date"
    assert dataset.typed.iloc[0, 0] == "01/02/2026"


@pytest.mark.parametrize("separator", [";", "\t"])
def test_delimiter_detection_preserves_header_when_sample_ends_in_a_quoted_cell(separator):
    header = ["name", "first", "second", "third", "fourth", "fifth"]
    field = "x" * 16_000 + "\ncontinued"
    raw = separator.join(header) + "\n" + separator.join(["entry", *[f'"{field}"'] * 5]) + "\n"
    assert raw[:65_536].count('"') % 2
    dataset = import_dataset(raw.encode(), "wide.csv")
    assert dataset.delimiter == separator
    assert dataset.columns == tuple(header)
    assert dataset.rows == (("entry", field, field, field, field, field),)
