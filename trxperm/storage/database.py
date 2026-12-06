import sqlite3
from pathlib import Path


class Database:
    def __init__(self, path: str | Path):
        self.connection = sqlite3.connect(path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))

    def close(self):
        self.connection.close()
