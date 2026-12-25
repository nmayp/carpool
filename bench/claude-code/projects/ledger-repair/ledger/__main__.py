import sys

from .book import Book
from .importer import load
from .report import render


def main(argv=None):
    """python3 -m ledger FILE.csv ...: the trial balance of the files' entries."""
    argv = sys.argv[1:] if argv is None else argv
    book = Book()
    for path in argv:
        load(book, path)
    print(render(book))
    return 0


if __name__ == "__main__":
    sys.exit(main())
