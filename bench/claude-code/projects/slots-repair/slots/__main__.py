import sys

from .agenda import load, summary
from .clock import minutes


def main(argv=None):
    """python3 -m slots AGENDA ROOM...: each room's free time between 08:00 and 18:00."""
    argv = sys.argv[1:] if argv is None else argv
    with open(argv[0], encoding="utf-8") as f:
        cal = load(f.read())
    print(summary(cal, argv[1:], minutes("08:00"), minutes("18:00")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
