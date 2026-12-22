"""Command line: python app.py rescore [--dry-run] [--all | RUN_ID ...]"""
import sys

from .app import Settings, build_context
from . import bundles


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] != "rescore":
        sys.exit("usage: app.py rescore [--dry-run] [--all | RUN_ID ...]")
    rest = [a for a in args[1:] if a not in ("--dry-run", "--all")]
    if not rest and "--all" not in args:
        sys.exit("name run ids or pass --all")
    bundles.rescore(build_context(Settings.from_env()), rest, dry_run="--dry-run" in args)
