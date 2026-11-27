"""Σημείο εκκίνησης του worker: python -m app.worker"""
import logging

from . import db
from .jobs import Worker


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    db.init()
    Worker().run()


if __name__ == "__main__":
    main()
