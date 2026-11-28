"""Example lever plugins. Load with --levers examples.levers.my_levers (run from the repo root), or set
CARPOOL_LEVERS, or expose them under the `carpool.levers` entry-point group of your own package."""
from carpool.levers import lever


@lever("small-groups", help="cap groups at 4 records, whatever the plan says")
def small_groups(ctx, arg):
    ctx.kwargs["max_batch"] = min(ctx.kwargs["max_batch"], int(arg or 4))


@lever("finetuned", help="answer with the backend registered as --extra-backend finetuned=<spec>")
def finetuned(ctx, arg):
    ctx.backend = ctx.backends.extra["finetuned"]()
