"""A journal, a ledger built from it, and a lock that a period cannot be posted into again.

Accounting separates two things that a single list of receipts blurs: the **journal** is what happened,
in order, one entry per transaction with its lines; the **ledger** is the same facts sorted by account.
A trial balance is computed from the ledger, and the journal is what an auditor reads to see why.

The lock is the part that makes both meaningful. Once a period is closed, a new entry dated inside it
would silently change a balance somebody already signed, so the journal refuses it (`period_locked`)
instead of accepting it and hoping nobody recomputes.

Each entry carries its own hash and the previous entry's, so the journal is a chain like the receipts;
the lock names the last entry it covered, so closing a period is a statement about a specific head.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import pathlib
from decimal import Decimal

import gama_money

SCHEME = "gama-l.journal/1"


class JournalError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message


def _canon(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _load(path: str) -> list:
    file = pathlib.Path(path)
    if not file.exists():
        return []
    entries = []
    for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            entries.append(json.loads(line))
        except ValueError:
            raise JournalError("journal_corrupt", "line %d is not JSON" % number) from None
    return entries


def _append(path: str, record: dict) -> None:
    file = pathlib.Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    with open(file, "a", encoding="utf-8") as fh:
        fh.write(_canon(record) + "\n")
        fh.flush()


def entry_hash(entry: dict) -> str:
    body = {key: entry[key] for key in ("scheme", "number", "date", "description", "lines",
                                        "prev", "currency")}
    return hashlib.sha256((SCHEME + "\n" + _canon(body)).encode()).hexdigest()


def normalise(lines: list, currency: str = "BAM") -> list:
    """Validate the lines of one entry: each has exactly one side, and the entry balances."""
    if not isinstance(lines, list) or not lines:
        raise JournalError("journal_no_lines", "an entry needs at least one line")
    out = []
    debit_total = Decimal(0)
    credit_total = Decimal(0)
    for index, line in enumerate(lines, 1):
        if not isinstance(line, dict) or "account" not in line:
            raise JournalError("journal_bad_line", "line %d has no account" % index)
        has_debit = "debit" in line
        has_credit = "credit" in line
        if has_debit == has_credit:
            raise JournalError("journal_bad_line",
                               "line %d must have exactly one of debit/credit" % index)
        side = "debit" if has_debit else "credit"
        try:
            units = gama_money.minor_units(str(line.get("currency") or currency))
        except gama_money.MoneyError as exc:
            raise JournalError("journal_bad_currency", str(exc)) from None
        text = str(line[side]).strip()
        if "." in text and len(text.split(".", 1)[1]) > units:
            raise JournalError("journal_scale",
                               "line %d: %s has more decimals than %s allows"
                               % (index, text, line.get("currency") or currency))
        try:
            amount = Decimal(text)
        except Exception:
            raise JournalError("journal_bad_amount",
                               "line %d: %r is not a number" % (index, line[side])) from None
        if amount < 0:
            raise JournalError("journal_bad_amount",
                               "line %d: amounts are positive; choose debit or credit" % index)
        record = {"account": str(line["account"]), side: str(amount)}
        for extra in ("description", "currency", "tax"):
            if line.get(extra):
                record[extra] = line[extra]
        out.append(record)
        if side == "debit":
            debit_total += amount
        else:
            credit_total += amount
    if debit_total != credit_total:
        raise JournalError("journal_unbalanced",
                           "debits %s do not equal credits %s" % (debit_total, credit_total))
    return out


def post(journal_path: str, entry: dict) -> dict:
    """Append one balanced entry, refusing a date inside a locked period."""
    date = str(entry.get("date") or "")[:10]
    try:
        datetime.date.fromisoformat(date)
    except ValueError:
        raise JournalError("journal_bad_date", "date must be YYYY-MM-DD") from None
    assert_open(journal_path, date)
    entries = _load(journal_path)
    # A journal and a receipts ledger are different record types. Appending one into the other produces a file
    # that neither tool can verify, and the error later is about a hash mismatch — which sends the reader
    # looking for corruption instead of a wrong path. Refuse at the door.
    for index, existing in enumerate(entries, 1):
        if existing.get("scheme") != SCHEME:
            raise JournalError("journal_wrong_file",
                              "record %d is not a journal entry (scheme %r): journal-post appends to a journal, "
                              "not to a receipts ledger" % (index, existing.get("scheme")))
    currency = str(entry.get("currency") or "BAM").upper()
    lines = normalise(entry.get("lines") or [], currency)
    number = "%s-%04d" % (date[:7].replace("-", ""), len(entries) + 1)
    record = {"scheme": SCHEME, "number": number, "date": date,
              "description": str(entry.get("description") or ""), "lines": lines,
              "currency": currency,
              "prev": entries[-1]["sha256"] if entries else "GENESIS"}
    record["sha256"] = entry_hash(record)
    _append(journal_path, record)
    return record


def locks_path(journal_path: str) -> str:
    return str(pathlib.Path(journal_path).with_suffix(".locks.jsonl"))


def lock_period(journal_path: str, period: str, seed: bytes | None = None) -> dict:
    """Close a month: nothing may be posted into it afterwards."""
    if len(period) != 7 or period[4] != "-":
        raise JournalError("journal_bad_period", "period must look like 2026-12")
    entries = _load(journal_path)
    inside = [entry for entry in entries if str(entry.get("date", "")).startswith(period)]
    record = {"scheme": SCHEME + ".lock", "period": period,
              "entries": len(inside),
              "head": inside[-1]["sha256"] if inside else "GENESIS",
              "journal_head": entries[-1]["sha256"] if entries else "GENESIS",
              "at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    if seed is not None:
        import base64

        import gama_receipt as R
        public = R.ed25519_public_key(seed)
        record.update({"sig_alg": "ed25519",
                       "key_id": hashlib.sha256(public).hexdigest()[:16],
                       "public_key": base64.b64encode(public).decode(),
                       "sig": base64.b64encode(
                           R.ed25519_sign(seed, (SCHEME + ".lock\n" + _canon(
                               {k: v for k, v in record.items() if k not in
                                ("sig", "sig_alg", "public_key", "key_id")})).encode())).decode()})
    _append(locks_path(journal_path), record)
    return record


def locks(journal_path: str) -> list:
    return _load(locks_path(journal_path))


def assert_open(journal_path: str, date: str) -> None:
    period = str(date)[:7]
    for record in locks(journal_path):
        if record.get("period") == period:
            raise JournalError("period_locked",
                               "%s is closed (%s); post into the next open period"
                               % (period, record.get("at")))


def verify(journal_path: str) -> dict:
    """Check the journal as a book: hashes, links, numbering, and that every entry balances."""
    entries = _load(journal_path)
    problems = []
    previous = "GENESIS"
    for index, entry in enumerate(entries, 1):
        if entry.get("prev") != previous:
            problems.append({"index": index, "error": "broken_chain"})
        if entry.get("sha256") != entry_hash(entry):
            problems.append({"index": index, "error": "hash_mismatch"})
        try:
            normalise(entry.get("lines") or [], entry.get("currency") or "BAM")
        except JournalError as exc:
            problems.append({"index": index, "error": exc.code})
        previous = entry.get("sha256")
    return {"ok": not problems, "entries": len(entries), "problems": problems[:20],
            "head": previous}


def balance(journal_path: str, period: str | None = None) -> dict:
    """The trial balance from the journal: per-account debit and credit sums, and their difference."""
    entries = _load(journal_path)
    accounts: dict = {}
    for entry in entries:
        if period and not str(entry.get("date", "")).startswith(period):
            continue
        for line in entry.get("lines") or []:
            slot = accounts.setdefault(line["account"], {"debit": Decimal(0), "credit": Decimal(0),
                                                         "currency": entry.get("currency", "BAM")})
            if "debit" in line:
                slot["debit"] += Decimal(line["debit"])
            else:
                slot["credit"] += Decimal(line["credit"])
    rows = {}
    debit_total = Decimal(0)
    credit_total = Decimal(0)
    for name, slot in sorted(accounts.items()):
        rows[name] = {"debit": str(gama_money.quantize(slot["debit"], slot["currency"])),
                      "credit": str(gama_money.quantize(slot["credit"], slot["currency"])),
                      "currency": slot["currency"]}
        debit_total += slot["debit"]
        credit_total += slot["credit"]
    return {"ok": debit_total == credit_total, "accounts": rows, "rows": len(rows),
            "period": period,
            "debit": str(debit_total), "credit": str(credit_total)}


def to_program(journal_path: str) -> str:
    """The journal as `prove` statements, so its entries also live in the receipt chain."""
    lines = []
    for entry in _load(journal_path):
        safe = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in entry["number"])
        body = ", ".join('"%s": "%s"' % (line["account"], line.get("debit") or line.get("credit"))
                         for line in entry["lines"])
        lines.append('prove %s = { date: "%s", description: "%s", lines: { %s } }'
                     % (safe, entry["date"], entry.get("description", "").replace('"', "'"), body))
    return "\n".join(lines) + ("\n" if lines else "")
