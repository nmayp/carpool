"""Compiled by carpool 0.3.0 from 150 logged calls.
Task: extract the vendor, invoice number, amount due and currency from an invoice
Held-out check (internal split of the log, exact match): answered 51 of 51; 51 matched the logged output (precision 100.0%, 95% lower bound 93.0%).
Returns None when unsure: send those inputs to the model.
Read this file before you deploy it: it runs as you.
"""
import re

_NUM = r'-?\d{1,3}(?:,\d{3})*(?:\.\d+)?|-?\d+(?:\.\d+)?'


def _parse_amount(s):
    s = s.replace(',', '')
    try:
        return float(s)
    except ValueError:
        return None


def solve(text):
    if not isinstance(text, str):
        return None
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if not lines:
        return None

    # header: invoice number and credit note detection
    m = re.match(r'^(INVOICE|CREDIT NOTE)\s+([A-Z]{1,5}-\d+)$', lines[0])
    if not m:
        return None
    kind, inv_no = m.group(1), m.group(2)

    # vendor
    vendors = []
    for l in lines:
        mv = re.match(r'^From:\s*(.+)$', l)
        if mv:
            vendors.append(mv.group(1).strip())
    if len(vendors) != 1 or not vendors[0]:
        return None
    vendor = vendors[0]

    # amount due lines
    due = []
    for l in lines:
        md = re.match(r'^Amount due:\s*(' + _NUM + r')\s*([A-Z]{3})$', l)
        if md:
            due.append((md.group(1), md.group(2)))
    if len(due) != 1:
        return None
    amt = _parse_amount(due[0][0])
    cur = due[0][1]
    if amt is None or cur not in ('EUR', 'USD', 'GBP'):
        return None

    # sanity: credit note must be negative, invoice positive
    if kind == 'CREDIT NOTE':
        if amt > 0:
            amt = -amt
    else:
        if amt < 0:
            return None
    if amt == 0:
        return None

    # consistency check against subtotal and VAT when present
    sub = vat = None
    for l in lines:
        ms = re.match(r'^Subtotal\s+(' + _NUM + r')\s*([A-Z]{3})$', l)
        if ms:
            if ms.group(2) != cur:
                return None
            sub = _parse_amount(ms.group(1))
        mt = re.match(r'^VAT\s+[\d.]+%\s+(' + _NUM + r')\s*([A-Z]{3})$', l)
        if mt:
            if mt.group(2) != cur:
                return None
            vat = _parse_amount(mt.group(1))
    if sub is not None and vat is not None:
        if abs(abs(amt) - (sub + vat)) > 0.02:
            return None

    return {'vendor': vendor, 'invoice_no': inv_no, 'total': amt, 'currency': cur}
