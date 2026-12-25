from .money import format_cents


def trial_balance(book):
    """([(account, cents)] for every account, by name; the total)."""
    rows = [(a, book.balance(a)) for a in book.accounts()]
    return rows, sum(c for _, c in rows)


def render(book):
    rows, total = trial_balance(book)
    width = max([len(a) for a, _ in rows] + [5])
    lines = [f"{a:<{width}}  {format_cents(c):>12}" for a, c in rows]
    lines.append(f"{'TOTAL':<{width}}  {format_cents(total):>12}")
    return "\n".join(lines)
