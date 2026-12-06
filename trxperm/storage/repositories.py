import hashlib
import json
import time
from datetime import UTC, datetime

from trxperm.models import PermissionUpdate, Relationship
from trxperm.storage.database import Database


def now() -> str:
    return datetime.now(UTC).isoformat()


class Repository:
    def __init__(self, database: Database):
        self.db = database.connection

    def bind_network(self, genesis_id: str):
        existing = self.db.execute("SELECT value FROM metadata WHERE name='genesis'").fetchone()
        if existing and existing[0] != genesis_id:
            raise ValueError("Database belongs to another blockchain")
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO metadata VALUES ('genesis',?)", (genesis_id,))

    def cache_get(self, key):
        row = self.db.execute(
            "SELECT payload FROM api_cache WHERE key=? AND expires>?", (key, time.time())
        ).fetchone()
        return json.loads(row[0]) if row else None

    def cache_put(self, key, value, ttl):
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO api_cache VALUES (?,?,?,?)",
                (key, json.dumps(value), time.time() + ttl, now()),
            )

    def checkpoint(self, name):
        row = self.db.execute("SELECT payload FROM scan_checkpoints WHERE name=?", (name,)).fetchone()
        return json.loads(row[0]) if row else None

    def set_checkpoint(self, name, payload):
        self.db.execute(
            "INSERT OR REPLACE INTO scan_checkpoints VALUES (?,?,?)", (name, json.dumps(payload), now())
        )

    def put_permissions(self, account, snapshot, permissions, source):
        self.db.execute("DELETE FROM permissions WHERE account=? AND snapshot=?", (account, snapshot))
        for p in permissions:
            self.db.execute(
                "INSERT INTO permissions VALUES (?,?,?,?,?,?,?)",
                (snapshot, account, p.id, p.type, p.model_dump_json(), source, now()),
            )
            self.db.executemany(
                "INSERT INTO permission_keys VALUES (?,?,?,?,?,?)",
                [(snapshot, account, p.id, k.address, k.weight, p.threshold) for k in p.keys],
            )

    def put_account(self, analysis):
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO accounts VALUES (?,?,?,?)",
                (analysis.address, analysis.status, analysis.source, analysis.fetched_at),
            )
            if analysis.status == "AVAILABLE":
                self.put_permissions(analysis.address, "current", analysis.permissions, analysis.source)
            else:
                self.db.execute(
                    "DELETE FROM permissions WHERE account=? AND snapshot='current'", (analysis.address,)
                )

    def put_update(self, update, source):
        self.db.execute(
            "INSERT OR REPLACE INTO permission_updates VALUES (?,?,?,?,?,?,?,?)",
            (
                update.txid,
                update.account,
                update.block,
                update.position,
                update.timestamp,
                update.model_dump_json(),
                source,
                now(),
            ),
        )
        self.put_permissions(update.account, update.txid, update.permissions, source)

    def updates(self, account):
        return [
            PermissionUpdate.model_validate_json(row[0])
            for row in self.db.execute(
                "SELECT payload FROM permission_updates WHERE account=? ORDER BY block,position", (account,)
            )
        ]

    def update_history_comparison(self, update):
        self.db.execute(
            "UPDATE permission_updates SET payload=? WHERE txid=?", (update.model_dump_json(), update.txid)
        )

    def put_signatures(self, signatures, source):
        with self.db:
            for s in signatures:
                self.db.execute(
                    "INSERT OR REPLACE INTO signatures VALUES (?,?,?,?,?,?,?,?)",
                    (
                        s.txid,
                        s.signature_index,
                        s.account,
                        s.signer,
                        s.block,
                        s.model_dump_json(),
                        source,
                        now(),
                    ),
                )

    def put_relationships(self, relationships):
        with self.db:
            for rel in relationships:
                payload = rel.model_dump_json()
                identity = hashlib.sha256(payload.encode()).hexdigest()
                self.db.execute(
                    "INSERT OR REPLACE INTO relationships VALUES (?,?,?,?,?,?,?,?)",
                    (identity, *rel.accounts, rel.key, rel.type, payload, "derived-public-data", now()),
                )

    def relationship(self, identity):
        row = self.db.execute("SELECT payload FROM relationships WHERE id=?", (identity,)).fetchone()
        return Relationship.model_validate_json(row[0]) if row else None

    def candidates(self, key):
        return [
            row[0]
            for row in self.db.execute(
                "SELECT DISTINCT account FROM permission_keys WHERE key_address=? AND snapshot!='current' AND account!=?",
                (key, key),
            )
        ]

    def block_status(self, number):
        row = self.db.execute("SELECT status FROM indexed_blocks WHERE number=?", (number,)).fetchone()
        return row[0] if row else None

    def covered(self, start, end):
        if end < start:
            return False
        count = self.db.execute(
            "SELECT COUNT(*) FROM indexed_blocks WHERE number BETWEEN ? AND ? AND status='OK'", (start, end)
        ).fetchone()[0]
        return count == end - start + 1

    def coverage(self):
        row = self.db.execute(
            "SELECT MIN(number),MAX(number),SUM(status='OK'),SUM(status!='OK') FROM indexed_blocks"
        ).fetchone()
        start, end, processed, skipped = row
        missing = 0 if start is None else end - start + 1 - (processed or 0) - (skipped or 0)
        return {
            "start_block": start,
            "end_block": end,
            "processed_blocks": processed or 0,
            "skipped_blocks": (skipped or 0) + missing,
            "unavailable_blocks": skipped or 0,
            "unrequested_gaps": missing,
            "indexed_updates": self.db.execute(
                "SELECT COUNT(*) FROM permission_updates WHERE block IN (SELECT number FROM indexed_blocks WHERE status='OK')"
            ).fetchone()[0],
            "scope": "LOCAL_PARTIAL_INDEX",
        }

    def save_block(self, number, block_id, updates, source):
        with self.db:
            for update in updates:
                self.put_update(update, source)
            self.db.execute(
                "INSERT OR REPLACE INTO indexed_blocks VALUES (?,?, 'OK',NULL,?,?)",
                (number, block_id, source, now()),
            )
            self.set_checkpoint("index:last_success", {"block": number})

    def skip_block(self, number, error, source):
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO indexed_blocks VALUES (?,NULL,'SKIPPED',?,?,?)",
                (number, error, source, now()),
            )

    def history_page(self, address, transactions, checkpoint, source):
        with self.db:
            for tx in transactions:
                listing = {key: tx[key] for key in ("txID", "blockNumber") if key in tx}
                self.db.execute(
                    "INSERT OR REPLACE INTO history_transactions VALUES (?,?,?,?,?)",
                    (address, tx["txID"], json.dumps(listing), source, now()),
                )
            self.set_checkpoint(f"history:{address}", checkpoint)

    def history_transactions(self, address):
        return [
            json.loads(r[0])
            for r in self.db.execute(
                "SELECT payload FROM history_transactions WHERE account=? ORDER BY rowid", (address,)
            )
        ]

    def resolved_transactions(self, account):
        return {
            row[0]: json.loads(row[1])
            for row in self.db.execute(
                "SELECT txid,payload FROM resolved_transactions WHERE account=?", (account,)
            )
        }

    def resolve_transaction(self, account, txid, observation, updates, source):
        with self.db:
            for update in updates:
                self.put_update(update, source)
            self.db.execute(
                "INSERT OR REPLACE INTO resolved_transactions VALUES (?,?,?,?,?)",
                (account, txid, json.dumps(observation), source, now()),
            )
