"""Safe loading of uploaded spreadsheets.

Files are identified by their content, not their name, and every failure is
reported in plain language. Data is read as-is: fixing it is the cleaning
step's job, and the raw upload is kept untouched so that cleaning can be undone.
"""

from __future__ import annotations

import csv
import io
import zipfile

import pandas as pd

from app.config import settings
from app.errors import AppError

_XLSX_MAGIC = b"PK\x03\x04"
_XLS_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_TEXT_ENCODINGS = ("utf-8-sig", "utf-8", "cp1252", "latin-1")


class FileRejected(AppError):
    def __init__(self, message: str) -> None:
        super().__init__("file_rejected", message, 400)


def detect_kind(content: bytes) -> str:
    """Return 'xlsx', 'xls' or 'csv' from the file's bytes."""
    if content.startswith(_XLSX_MAGIC):
        return "xlsx"
    if content.startswith(_XLS_MAGIC):
        return "xls"
    sample = content[:4096]
    if b"\x00" in sample:
        raise FileRejected("This doesn't look like a spreadsheet. Please upload a CSV or Excel file.")
    return "csv"


def _decode(content: bytes) -> str:
    for encoding in _TEXT_ENCODINGS:
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise FileRejected("We couldn't read the text in this file. Try saving it as UTF-8 CSV.")


def _sniff_delimiter(text: str) -> str:
    sample = "\n".join(text.splitlines()[:50])
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        return ","


def _read_csv(content: bytes) -> pd.DataFrame:
    text = _decode(content)
    if not text.strip():
        raise FileRejected("This file is empty.")
    delimiter = _sniff_delimiter(text)
    # Read the header ourselves: pandas would rename duplicates to "name.1".
    header = next(csv.reader(io.StringIO(text), delimiter=delimiter), [])
    try:
        return pd.read_csv(
            io.StringIO(text),
            sep=delimiter,
            header=0,
            names=_unique_column_names(header),
            nrows=settings.max_rows + 1,
            skipinitialspace=True,
            low_memory=False,
        )
    except pd.errors.EmptyDataError as exc:
        raise FileRejected("This file is empty.") from exc
    except pd.errors.ParserError as exc:
        raise FileRejected(
            "We couldn't read the rows in this file. Check that every row has the same columns."
        ) from exc


MAX_UNPACKED_XLSX_BYTES = 250 * 1024 * 1024


def _check_unpacked_size(content: bytes) -> None:
    """An .xlsx is a zip: a small upload can unpack to gigabytes (a "zip bomb"). Check before opening it."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            unpacked = sum(info.file_size for info in archive.infolist())
    except zipfile.BadZipFile as exc:
        raise FileRejected(
            "We couldn't open this Excel file. Try re-saving it, or export it as CSV."
        ) from exc
    if unpacked > MAX_UNPACKED_XLSX_BYTES:
        raise FileRejected(
            "This Excel file is too large once opened. Please export the sheet you need as CSV."
        )


def _read_excel(content: bytes, kind: str) -> pd.DataFrame:
    """Read every sheet and keep the one with the most filled cells: workbooks often open on a cover or
    notes sheet, with the real table further in."""
    engine = "openpyxl" if kind == "xlsx" else "xlrd"
    if kind == "xlsx":
        _check_unpacked_size(content)
    try:
        sheets = pd.read_excel(
            io.BytesIO(content), engine=engine, sheet_name=None, nrows=settings.max_rows + 1
        )
        if not sheets:
            return pd.DataFrame()
        return max(sheets.values(), key=lambda sheet: int(sheet.notna().sum().sum()))
    except Exception as exc:  # corrupt workbooks raise many different errors
        raise FileRejected(
            "We couldn't open this Excel file. Try re-saving it, or export it as CSV."
        ) from exc


def _unique_column_names(columns: list[object]) -> list[str]:
    seen: dict[str, int] = {}
    result = []
    for index, raw in enumerate(columns):
        name = str(raw).strip()
        if not name or name.lower().startswith("unnamed:"):
            name = f"Column {index + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name} ({seen[name]})"
        else:
            seen[name] = 1
        result.append(name)
    return result


def tidy_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Structural tidy-up only: names, fully empty rows/columns, storage dtypes."""
    df = df.dropna(how="all").dropna(axis=1, how="all")
    df.columns = _unique_column_names(list(df.columns))
    df = df.reset_index(drop=True)
    # Mixed-type object columns are stored as text; the cleaning step decides
    # what they really are.
    for column in df.columns:
        if df[column].dtype == object or pd.api.types.is_string_dtype(df[column].dtype):
            df[column] = df[column].astype("string")
    return df


def load_table(content: bytes) -> pd.DataFrame:
    if len(content) == 0:
        raise FileRejected("This file is empty.")
    if len(content) > settings.max_upload_bytes:
        limit_mb = settings.max_upload_bytes // (1024 * 1024)
        raise FileRejected(f"This file is larger than {limit_mb} MB. Please upload a smaller file.")

    kind = detect_kind(content)
    df = _read_csv(content) if kind == "csv" else _read_excel(content, kind)

    if len(df) > settings.max_rows:
        raise FileRejected(
            f"This file has more than {settings.max_rows:,} rows. Please upload a smaller extract."
        )
    df = tidy_frame(df)
    if df.empty or len(df.columns) == 0:
        raise FileRejected("We couldn't find any data in this file.")
    if len(df.columns) > settings.max_columns:
        raise FileRejected(
            f"This file has more than {settings.max_columns} columns. "
            "Please keep only the columns you want analysed."
        )
    if len(df.columns) == 1 and len(df) > 0:
        # A single column usually means the separator was misread.
        only = str(df.columns[0])
        if any(sep in only for sep in (";", "\t", "|")):
            raise FileRejected("We couldn't tell how the columns in this file are separated.")
    return df
