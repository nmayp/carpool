"""Hand-written stand-in for what `carpool compile` could produce for the invoices workload.

Written by hand, not compiled: it exists so the suite can exercise the compiled-code path (code answers first,
its answers are validated, the model handles what it abstains on). Running `carpool compile` on this
workload has not been measured. It abstains on credit notes and reprints, the cases a regex gets wrong.
"""
import re


def solve(text):
    if "reprint" in text or text.startswith("CREDIT NOTE"):
        return None
    no = re.search(r"^INVOICE ([A-Z]{2}-\d{4,6})$", text, re.M)
    vendor = re.search(r"^From: (.+)$", text, re.M)
    due = re.search(r"^Amount due: (-?[\d,]+\.\d{2}) (EUR|USD|GBP)$", text, re.M)
    if not (no and vendor and due):
        return None
    return {"vendor": vendor.group(1).strip(), "invoice_no": no.group(1),
            "total": float(due.group(1).replace(",", "")), "currency": due.group(2)}
