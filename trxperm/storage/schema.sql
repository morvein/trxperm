PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS accounts (
 address TEXT PRIMARY KEY, status TEXT NOT NULL, source TEXT NOT NULL, fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS permissions (
 snapshot TEXT NOT NULL, account TEXT NOT NULL, permission_id INTEGER NOT NULL,
 kind TEXT NOT NULL, payload TEXT NOT NULL, source TEXT NOT NULL, fetched_at TEXT NOT NULL,
 PRIMARY KEY(snapshot,account,permission_id)
);
CREATE INDEX IF NOT EXISTS permissions_account ON permissions(account);
CREATE TABLE IF NOT EXISTS permission_keys (
 snapshot TEXT NOT NULL, account TEXT NOT NULL, permission_id INTEGER NOT NULL,
 key_address TEXT NOT NULL, weight INTEGER NOT NULL, threshold INTEGER NOT NULL,
 PRIMARY KEY(snapshot,account,permission_id,key_address),
 FOREIGN KEY(snapshot,account,permission_id) REFERENCES permissions(snapshot,account,permission_id)
 ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS keys_reverse ON permission_keys(key_address,account);
CREATE TABLE IF NOT EXISTS permission_updates (
 txid TEXT PRIMARY KEY, account TEXT NOT NULL, block INTEGER NOT NULL, position INTEGER NOT NULL,
 timestamp INTEGER NOT NULL, payload TEXT NOT NULL, source TEXT NOT NULL, fetched_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS updates_account_block ON permission_updates(account,block,position);
CREATE INDEX IF NOT EXISTS updates_block ON permission_updates(block);
CREATE TABLE IF NOT EXISTS signatures (
 txid TEXT NOT NULL, signature_index INTEGER NOT NULL, account TEXT NOT NULL,
 signer TEXT, block INTEGER NOT NULL, payload TEXT NOT NULL, source TEXT NOT NULL, fetched_at TEXT NOT NULL,
 PRIMARY KEY(txid,signature_index)
);
CREATE INDEX IF NOT EXISTS signatures_account ON signatures(account);
CREATE INDEX IF NOT EXISTS signatures_signer ON signatures(signer);
CREATE INDEX IF NOT EXISTS signatures_block ON signatures(block);
CREATE TABLE IF NOT EXISTS relationships (
 id TEXT PRIMARY KEY, account_a TEXT NOT NULL, account_b TEXT NOT NULL,
 key_address TEXT NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL,
 source TEXT NOT NULL, fetched_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS relationships_accounts ON relationships(account_a,account_b);
CREATE INDEX IF NOT EXISTS relationships_key ON relationships(key_address);
CREATE TABLE IF NOT EXISTS indexed_blocks (
 number INTEGER PRIMARY KEY, block_id TEXT, status TEXT NOT NULL,
 error TEXT, source TEXT NOT NULL, fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS scan_checkpoints (
 name TEXT PRIMARY KEY, payload TEXT NOT NULL, fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS api_cache (
 key TEXT PRIMARY KEY, payload TEXT NOT NULL, expires REAL NOT NULL, fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS history_transactions (
 account TEXT NOT NULL, txid TEXT NOT NULL, payload TEXT NOT NULL,
 source TEXT NOT NULL, fetched_at TEXT NOT NULL, PRIMARY KEY(account,txid)
);
CREATE TABLE IF NOT EXISTS resolved_transactions (
 account TEXT NOT NULL, txid TEXT NOT NULL, payload TEXT NOT NULL,
 source TEXT NOT NULL, fetched_at TEXT NOT NULL, PRIMARY KEY(account,txid)
);
CREATE TABLE IF NOT EXISTS metadata (name TEXT PRIMARY KEY, value TEXT NOT NULL);
