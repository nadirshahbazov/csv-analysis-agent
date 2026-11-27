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
