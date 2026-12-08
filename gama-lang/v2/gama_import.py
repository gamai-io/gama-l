"""Reading an ERP export without guessing its format.

Every accounting export is a CSV with a different dialect: `;` and `1.234,56` in one country, `,` and
`1,234.56` in the next, and a header row that may or may not be there. The dangerous part is not the
parsing — it is silently reading `1.234` as one point two three four in one file and one thousand
two hundred thirty four in another, then signing a closing over the wrong number.

So the dialect is an argument, never a guess: `--map` names the delimiter, the decimal separator and
which column is which. A row that does not parse is a refusal with its line number, and a period whose
debits and credits do not cancel is `close_unbalanced` — not a closing with a rounding plug.
"""
from __future__ import annotations

import csv
import io
import json
from decimal import Decimal, InvalidOperation

import gama_money

REQUIRED = ("amount",)


class ImportError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message


def parse_map(text: str | dict) -> dict:
    """Read the dialect description. Defaults are explicit and boring: `,`, `.`, BAM."""
    try:
        spec = json.loads(text) if isinstance(text, str) else dict(text)
    except ValueError as exc:
        raise ImportError("import_bad_map", "map is not JSON: %s" % exc) from None
    if not isinstance(spec, dict):
        raise ImportError("import_bad_map", "map must be an object")
    columns = spec.get("columns")
    if not isinstance(columns, dict) or "amount" not in columns:
        raise ImportError("import_bad_map", "columns must name at least `amount`")
    return {"delimiter": spec.get("delimiter", ";"),
            "decimal": spec.get("decimal", ","),
            "thousands": spec.get("thousands", "."),
            "currency": str(spec.get("currency", "BAM")).upper(),
            "header": bool(spec.get("header", True)),
            "account_default": spec.get("account_default", "unassigned"),
            "columns": {key: str(value) for key, value in columns.items()}}


def _decimal(text: str, spec: dict) -> Decimal:
    raw = str(text).strip().replace("\u00a0", "").replace(" ", "")
    if not raw:
        raise ImportError("close_not_amount", "empty amount")
    if spec["thousands"] and spec["thousands"] != spec["decimal"]:
        raw = raw.replace(spec["thousands"], "")
    if spec["decimal"] != ".":
        raw = raw.replace(spec["decimal"], ".")
    negative = raw.startswith("-") or (raw.startswith("(") and raw.endswith(")"))
    raw = raw.strip("()").lstrip("-+")
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise ImportError("close_not_amount", "%r is not a number" % text) from None
    return -value if negative else value


def read_rows(text: str, spec: dict) -> list:
    """Rows as records; the header row is used by name when the map names columns by title."""
    reader = csv.reader(io.StringIO(text), delimiter=spec["delimiter"])
    rows = list(reader)
    if not rows:
        raise ImportError("import_empty", "the file has no rows")
    header = None
    if spec["header"]:
        header = rows[0]
        rows = rows[1:]
    index = {}
    for field, column in spec["columns"].items():
        if header is not None and column in header:
            index[field] = header.index(column)
        elif str(column).isdigit():
            index[field] = int(column)
        else:
            raise ImportError("import_bad_map",
                              "column %r for %s is neither in the header nor a number"
                              % (column, field))
    records = []
    for line_number, row in enumerate(rows, 2 if header is not None else 1):
        if not any(cell.strip() for cell in row):
            continue
        def cell(field):
            position = index.get(field)
            if position is None or position >= len(row):
                return ""
            return row[position]
        try:
            amount = _decimal(cell("amount"), spec)
        except ImportError as exc:
            raise ImportError(exc.code, "line %d: %s" % (line_number, exc.message)) from None
        record = {"amount": str(gama_money.quantize(amount, spec["currency"])),
                  "currency": spec["currency"],
                  "account": cell("account") or spec["account_default"],
                  "number": cell("number") or "",
                  "date": cell("date") or ""}
        for extra in ("debit", "credit"):
            if extra in index:
                try:
                    record[extra] = str(gama_money.quantize(_decimal(cell(extra), spec),
                                                            spec["currency"]))
                except ImportError as exc:
                    raise ImportError(exc.code, "line %d: %s" % (line_number, exc.message)) from None
        records.append(record)
    if not records:
        raise ImportError("import_empty", "no data rows")
    return records


def totals(records: list, spec: dict) -> dict:
    """Per-account totals, and the debit/credit check when both columns exist."""
    accounts: dict = {}
    for record in records:
        slot = accounts.setdefault(record["account"],
                                   {"currency": record["currency"], "count": 0, "total": Decimal(0)})
        if slot["currency"] != record["currency"]:
            raise ImportError("close_mixed_currency",
                              "account %s mixes %s and %s" %
                              (record["account"], slot["currency"], record["currency"]))
        slot["count"] += 1
        slot["total"] += Decimal(record["amount"])
    result = {"accounts": {name: {"currency": slot["currency"], "count": slot["count"],
                                  "total": str(gama_money.quantize(slot["total"],
                                                                   slot["currency"]))}
                           for name, slot in sorted(accounts.items())},
              "rows": len(records)}
    if all("debit" in record and "credit" in record for record in records):
        debit = sum(Decimal(record["debit"]) for record in records)
        credit = sum(Decimal(record["credit"]) for record in records)
        result["debit"] = str(gama_money.quantize(debit, spec["currency"]))
        result["credit"] = str(gama_money.quantize(credit, spec["currency"]))
        result["balanced"] = debit == credit
        if debit != credit:
            raise ImportError("close_unbalanced",
                              "debits %s do not equal credits %s"
                              % (result["debit"], result["credit"]))
    return result


def to_program(records: list) -> str:
    """A `.gm` program of `prove` statements, so the hashes are made by the interpreter, not here."""
    lines = []
    for index, record in enumerate(records, 1):
        name = record["number"] or ("row%d" % index)
        safe = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in name)
        if not safe or safe[0].isdigit():
            safe = "r_" + safe
        fields = ", ".join('%s: "%s"' % (key, record[key])
                           for key in ("account", "currency", "amount", "number", "date")
                           if record.get(key))
        lines.append("prove %s = { %s }" % (safe, fields))
    return "\n".join(lines) + "\n"
