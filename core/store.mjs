// Persistent network state (node identities + message log) on Node's built-in SQLite.
import { DatabaseSync } from 'node:sqlite'
import { mkdirSync } from 'node:fs'
import { dirname } from 'node:path'

const SCHEMA = `
CREATE TABLE IF NOT EXISTS nodes (
  node_id     TEXT PRIMARY KEY,
  name        TEXT NOT NULL,
  type        TEXT NOT NULL,
  token_hash  TEXT NOT NULL UNIQUE,
  status      TEXT NOT NULL DEFAULT 'AWAY',
  created_at  TEXT NOT NULL,
  connected_at TEXT NOT NULL,
  last_seen   TEXT NOT NULL,
  revoked_at  TEXT
);
CREATE TABLE IF NOT EXISTS messages (
  seq       INTEGER PRIMARY KEY AUTOINCREMENT,
  id        TEXT NOT NULL UNIQUE,
  from_id   TEXT NOT NULL,
  from_name TEXT NOT NULL,
  to_id     TEXT NOT NULL,
  body      TEXT NOT NULL,
  ts        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS messages_to ON messages(to_id, seq);
`

const now = () => new Date().toISOString()

export function openStore(path) {
  if (path !== ':memory:') mkdirSync(dirname(path), { recursive: true })
  const db = new DatabaseSync(path)
  db.exec('PRAGMA foreign_keys=ON')
  if (path !== ':memory:') db.exec('PRAGMA journal_mode=WAL')
  db.exec(SCHEMA)
  // Nobody has a live stream right after a restart.
  db.prepare("UPDATE nodes SET status='AWAY' WHERE status='ONLINE' AND revoked_at IS NULL").run()

  const q = {
    insert: db.prepare(`INSERT INTO nodes(node_id,name,type,token_hash,status,created_at,connected_at,last_seen)
                        VALUES (?,?,?,?,?,?,?,?)`),
    byToken: db.prepare('SELECT * FROM nodes WHERE token_hash=? AND revoked_at IS NULL'),
    byId: db.prepare('SELECT * FROM nodes WHERE node_id=? AND revoked_at IS NULL'),
    list: db.prepare('SELECT * FROM nodes WHERE revoked_at IS NULL ORDER BY last_seen DESC LIMIT 500'),
    count: db.prepare('SELECT COUNT(*) AS n FROM nodes WHERE revoked_at IS NULL'),
    status: db.prepare('UPDATE nodes SET status=?, last_seen=? WHERE node_id=?'),
    connected: db.prepare("UPDATE nodes SET status='ONLINE', connected_at=?, last_seen=? WHERE node_id=?"),
    touch: db.prepare('UPDATE nodes SET last_seen=? WHERE node_id=?'),
    rotate: db.prepare('UPDATE nodes SET token_hash=? WHERE node_id=? AND revoked_at IS NULL'),
    revoke: db.prepare("UPDATE nodes SET revoked_at=?, status='OFFLINE', token_hash='revoked:'||node_id WHERE node_id=?"),
    addMsg: db.prepare('INSERT INTO messages(id,from_id,from_name,to_id,body,ts) VALUES (?,?,?,?,?,?)'),
    since: db.prepare(`SELECT * FROM messages WHERE seq>? AND (to_id='NETWORK' OR to_id=? OR from_id=?)
                       ORDER BY seq LIMIT 100`),
    trim: db.prepare('DELETE FROM messages WHERE seq < (SELECT MAX(seq) FROM messages) - ?'),
  }

  return {
    createNode({ nodeId, name, type, tokenHash, status = 'AWAY' }) {
      const t = now()
      q.insert.run(nodeId, name, type, tokenHash, status, t, t, t)
      return q.byId.get(nodeId)
    },
    nodeByTokenHash: hash => q.byToken.get(hash),
    node: id => q.byId.get(id),
    nodes: () => q.list.all(),
    count: () => q.count.get().n,
    setStatus: (id, status) => q.status.run(status, now(), id),
    markConnected: id => { const t = now(); q.connected.run(t, t, id) },
    touch: id => q.touch.run(now(), id),
    rotateToken: (id, hash) => q.rotate.run(hash, id).changes === 1,
    revoke: id => q.revoke.run(now(), id).changes === 1,
    addMessage(p) {
      const r = q.addMsg.run(p.id, p.from, p.fromName, p.to, p.message, p.timestamp)
      if (Number(r.lastInsertRowid) % 500 === 0) q.trim.run(5000)   // keep the log bounded
      return Number(r.lastInsertRowid)
    },
    messagesSince: (seq, nodeId) => q.since.all(seq, nodeId, nodeId),
    close: () => db.close(),
  }
}
