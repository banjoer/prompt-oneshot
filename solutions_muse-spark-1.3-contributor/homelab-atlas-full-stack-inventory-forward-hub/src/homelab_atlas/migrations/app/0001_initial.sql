-- Atlas application schema (app.db). Exactly the fixed schema.
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_migrations (
  version TEXT PRIMARY KEY,
  applied_at TEXT NOT NULL
);

CREATE TABLE devices (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'unknown'
    CHECK (kind IN ('phone','printer','laptop','server','vps','shelly','iot','other','unknown')),
  notes TEXT NOT NULL DEFAULT '',
  ignored INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL DEFAULT 'unknown'
    CHECK (state IN ('online','offline','unknown')),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE interfaces (
  id TEXT PRIMARY KEY,
  device_id TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
  mac TEXT,
  ip TEXT NOT NULL,
  network_type TEXT NOT NULL
    CHECK (network_type IN ('lan','wifi','cellular','ssh','public','loopback')),
  segment TEXT NOT NULL
    CHECK (segment IN ('home','vps','other')),
  source TEXT NOT NULL
    CHECK (source IN ('arp','icmp','agent','ssh','shelly','self','manual')),
  confidence REAL NOT NULL DEFAULT 1.0,
  first_seen TEXT NOT NULL,
  last_seen TEXT NOT NULL,
  UNIQUE(device_id, ip, network_type)
);
CREATE INDEX idx_interfaces_mac ON interfaces(mac);
CREATE INDEX idx_interfaces_ip ON interfaces(ip);
CREATE INDEX idx_interfaces_last_seen ON interfaces(last_seen);

CREATE TABLE services (
  id TEXT PRIMARY KEY,
  device_id TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  local_host TEXT NOT NULL DEFAULT '127.0.0.1',
  local_port INTEGER NOT NULL,
  vps_port INTEGER,
  protocol TEXT NOT NULL DEFAULT 'tcp',
  health_path TEXT,
  enabled INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(device_id, name, local_port)
);

CREATE TABLE forwards (
  id TEXT PRIMARY KEY,
  device_id TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
  direction TEXT NOT NULL DEFAULT 'remote'
    CHECK (direction IN ('remote','local')),
  bind_addr TEXT NOT NULL DEFAULT '127.0.0.1',
  bind_port INTEGER NOT NULL CHECK (bind_port BETWEEN 20000 AND 29999),
  target_host TEXT NOT NULL DEFAULT '127.0.0.1',
  target_port INTEGER NOT NULL CHECK (target_port BETWEEN 1 AND 65535),
  protocol TEXT NOT NULL DEFAULT 'tcp'
    CHECK (protocol IN ('tcp','http')),
  enabled INTEGER NOT NULL DEFAULT 1,
  desired_state TEXT NOT NULL DEFAULT 'up'
    CHECK (desired_state IN ('up','down')),
  last_verified_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(bind_addr, bind_port)
);
CREATE INDEX idx_forwards_device ON forwards(device_id);

CREATE TABLE ssh_sessions (
  id TEXT PRIMARY KEY,
  ssh_user TEXT NOT NULL,
  source_ip TEXT,
  pid INTEGER,
  started_at TEXT,
  last_seen TEXT NOT NULL,
  raw TEXT
);

CREATE TABLE listeners (
  bind_addr TEXT NOT NULL,
  port INTEGER NOT NULL,
  pid INTEGER,
  ssh_user TEXT,
  session_id TEXT REFERENCES ssh_sessions(id) ON DELETE SET NULL,
  observed_at TEXT NOT NULL,
  PRIMARY KEY(bind_addr, port)
);

CREATE TABLE collectors (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('collector','agent','self')),
  interval_s INTEGER NOT NULL DEFAULT 60,
  last_seen_at TEXT,
  last_error TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE device_credentials (
  id TEXT PRIMARY KEY,
  device_id TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('ssh_key','ingest_token')),
  identifier TEXT NOT NULL,
  secret_hash TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX idx_credentials_device ON device_credentials(device_id);

CREATE TABLE events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  device_id TEXT,
  event_type TEXT NOT NULL,
  at TEXT NOT NULL,
  detail TEXT
);
CREATE INDEX idx_events_device ON events(device_id, at);

CREATE TABLE audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL,
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  entity TEXT NOT NULL,
  before TEXT,
  after TEXT
);
CREATE INDEX idx_audit_at ON audit(at);

CREATE TABLE settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
