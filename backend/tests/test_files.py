from __future__ import annotations

import io

import pandas as pd
import pytest

from app.config import settings
from app.core.files import FileRejected, detect_kind, load_table


def test_reads_plain_csv():
    df = load_table(b"city,sales\nPune,10\nDelhi,20\n")
    assert list(df.columns) == ["city", "sales"]
    assert len(df) == 2


def test_sniffs_semicolon_delimiter():
    df = load_table(b"city;sales\nPune;10\nDelhi;20\n")
    assert list(df.columns) == ["city", "sales"]


def test_reads_latin1_text():
    df = load_table("name,amount\nJosé,5\n".encode("latin-1"))
    assert df.loc[0, "name"] == "José"


def test_reads_xlsx():
    buffer = io.BytesIO()
    pd.DataFrame({"a": [1, 2], "b": ["x", "y"]}).to_excel(buffer, index=False)
    df = load_table(buffer.getvalue())
    assert detect_kind(buffer.getvalue()) == "xlsx"
    assert list(df.columns) == ["a", "b"]


def test_xlsx_uses_the_sheet_with_the_data():
    """A cover or notes sheet first must not hide the real table on a later sheet."""
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer) as writer:
        pd.DataFrame({"note": ["Quarterly export"]}).to_excel(writer, sheet_name="Cover", index=False)
        pd.DataFrame({"region": ["N", "S", "E"], "sales": [1, 2, 3]}).to_excel(
            writer, sheet_name="Data", index=False
        )
    df = load_table(buffer.getvalue())
    assert list(df.columns) == ["region", "sales"]
    assert len(df) == 3


def test_xlsx_that_unpacks_to_gigabytes_is_refused(monkeypatch):
    from app.core import files

    buffer = io.BytesIO()
    pd.DataFrame({"a": range(1000)}).to_excel(buffer, index=False)
    monkeypatch.setattr(files, "MAX_UNPACKED_XLSX_BYTES", 1000)
    with pytest.raises(FileRejected, match="too large once opened"):
        load_table(buffer.getvalue())


def test_drops_empty_rows_and_columns_and_fixes_names():
    df = load_table(b"a,,a\n1,,2\n,,\n3,,4\n")
    assert list(df.columns) == ["a", "a (2)"]
    assert len(df) == 2


def test_mixed_columns_become_text():
    df = load_table(b'price\n100\n"\xe2\x82\xb91,200"\n')
    assert str(df["price"].dtype) == "string"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"", "empty"),
        (b"   \n", "empty"),
        (b"\x00\x01binary\x00", "doesn't look like a spreadsheet"),
        (b"PK\x03\x04not really excel", "couldn't open this Excel"),
    ],
)
def test_rejects_bad_files(content, message):
    with pytest.raises(FileRejected) as exc:
        load_table(content)
    assert message in exc.value.message


def test_rejects_too_many_rows(monkeypatch):
    monkeypatch.setattr(settings, "max_rows", 3)
    with pytest.raises(FileRejected, match="more than 3 rows"):
        load_table(b"a\n1\n2\n3\n4\n")


def test_rejects_too_large(monkeypatch):
    monkeypatch.setattr(settings, "max_upload_bytes", 10)
    with pytest.raises(FileRejected, match="larger than"):
        load_table(b"a,b\n1,2\n3,4\n5,6\n")
