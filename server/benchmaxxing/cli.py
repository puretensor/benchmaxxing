"""Command line: python app.py {rescore,latency} [--dry-run] [--all | RUN_ID ...]"""
import sys

from .app import Settings, build_context
from . import bundles, scoring


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] not in ("rescore", "latency"):
        sys.exit("usage: app.py rescore [--dry-run] [--all | RUN_ID ...]\n"
                 "       app.py latency [--dry-run] [--all | RUN_ID ...]")
    rest = [a for a in args[1:] if a not in ("--dry-run", "--all")]
    if not rest and "--all" not in args:
        sys.exit("name run ids or pass --all")
    if args[0] == "latency":
        if (rest and "--all" in args) or not all(map(scoring.valid_id, rest)):
            sys.exit("name run ids or pass --all")
        try:
            bundles.backfill_latency(Settings.from_env(), rest, dry_run="--dry-run" in args)
        except FileNotFoundError as e:
            sys.exit(str(e))
        return
    bundles.rescore(build_context(Settings.from_env()), rest, dry_run="--dry-run" in args)
