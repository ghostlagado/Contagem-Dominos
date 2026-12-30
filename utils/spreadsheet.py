"""Leitura simples de planilhas CSV e XLSX sem dependencias externas."""

import csv
import io
import re
import unicodedata
import zipfile
from xml.etree import ElementTree as ET


MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 8 * 1024 * 1024
MAX_ZIP_ENTRIES = 200


class SpreadsheetError(Exception):
    pass


def _clean(value):
    if value is None:
        return ""
    return str(value).strip()


def _parse_csv(content):
    text = None
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise SpreadsheetError("Nao foi possivel ler o arquivo CSV.")

    lines = text.splitlines()
    delimiter = ";"
    for line in lines:
        if line.strip():
            counts = {sep: line.count(sep) for sep in (";", ",", "\t")}
            delimiter = max(counts, key=counts.get)
            break

    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    return [[_clean(cell) for cell in row] for row in reader]


def _local_name(tag):
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _texts(node):
    parts = []
    for child in node.iter():
        if _local_name(child.tag) == "t" and child.text:
            parts.append(child.text)
    return "".join(parts)


def _cell_column(reference):
    match = re.match(r"([A-Za-z]+)", reference or "")
    if not match:
        return None
    value = 0
    for char in match.group(1).upper():
        value = value * 26 + (ord(char) - ord("A") + 1)
    return value - 1


def _read_entry(archive, name):
    """Le um membro do ZIP com limite real de bytes descomprimidos."""
    chunks = []
    total = 0
    with archive.open(name) as stream:
        while True:
            chunk = stream.read(64 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_UNCOMPRESSED_BYTES:
                raise SpreadsheetError(
                    "O conteudo descomprimido da planilha e muito grande."
                )
            chunks.append(chunk)
    return b"".join(chunks)


def _parse_xlsx(content):
    if len(content) > MAX_UPLOAD_BYTES:
        raise SpreadsheetError("A planilha deve ter no maximo 2 MB.")
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except (zipfile.BadZipFile, OSError) as error:
        raise SpreadsheetError("Arquivo XLSX invalido.") from error

    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise SpreadsheetError("A planilha XLSX possui muitas entradas.")
        total_size = sum(info.file_size for info in infos)
        if total_size > MAX_UNCOMPRESSED_BYTES:
            raise SpreadsheetError("O conteudo descomprimido da planilha e muito grande.")
        names = {info.filename for info in infos}
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(_read_entry(archive, "xl/sharedStrings.xml"))
            for item in root:
                if _local_name(item.tag) == "si":
                    shared.append(_texts(item))

        sheet_name = "xl/worksheets/sheet1.xml"
        if sheet_name not in names:
            candidates = sorted(
                name for name in names
                if name.startswith("xl/worksheets/sheet") and name.endswith(".xml")
            )
            if not candidates:
                raise SpreadsheetError("A planilha nao possui abas legiveis.")
            sheet_name = candidates[0]

        try:
            root = ET.fromstring(_read_entry(archive, sheet_name))
        except ET.ParseError as error:
            raise SpreadsheetError("Nao foi possivel ler a planilha XLSX.") from error

        rows = []
        for row_node in root.iter():
            if _local_name(row_node.tag) != "row":
                continue
            values = {}
            next_index = 0
            for cell in row_node:
                if _local_name(cell.tag) != "c":
                    continue
                index = _cell_column(cell.attrib.get("r"))
                if index is None:
                    index = next_index
                next_index = index + 1
                cell_type = cell.attrib.get("t", "")
                value = ""
                if cell_type == "inlineStr":
                    value = _texts(cell)
                else:
                    raw = None
                    for child in cell:
                        if _local_name(child.tag) == "v":
                            raw = child.text
                            break
                    if raw is not None:
                        if cell_type == "s":
                            try:
                                value = shared[int(raw)]
                            except (ValueError, IndexError):
                                value = ""
                        elif cell_type == "b":
                            value = "1" if raw == "1" else "0"
                        else:
                            value = raw
                values[index] = _clean(value)
            if values:
                width = max(values) + 1
                rows.append([values.get(i, "") for i in range(width)])
            else:
                rows.append([])
        return rows


def parse_spreadsheet(filename, content):
    if not content:
        raise SpreadsheetError("Envie uma planilha CSV ou XLSX.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise SpreadsheetError("A planilha deve ter no maximo 2 MB.")
    lower = (filename or "").lower()
    if lower.endswith(".xlsx"):
        return _parse_xlsx(content)
    if lower.endswith(".csv") or lower.endswith(".txt"):
        return _parse_csv(content)
    raise SpreadsheetError("Formato nao suportado. Envie um arquivo .csv ou .xlsx.")


def normalize_header(value):
    text = unicodedata.normalize("NFKD", _clean(value))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
    return text
