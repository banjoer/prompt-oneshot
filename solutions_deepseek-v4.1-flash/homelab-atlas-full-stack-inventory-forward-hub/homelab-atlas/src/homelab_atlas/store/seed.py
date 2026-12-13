"""Deterministic demo seed. Idempotent: does nothing when devices exist."""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import timedelta

from ..core.ids import new_ulid
from ..core.identity import normalize_mac
from ..core.time import iso, now_iso, utc_now
from ..settings import Settings
from . import db

T0 = utc_now()


def ago(seconds: int) -> str:
    return iso(T0 - timedelta(seconds=seconds))


CORE_DEVICES = [
    ("dev-hub", "hub", "vps", "online", "Public VPS; hosts the hub", [
        ("public", "203.0.113.10", None, "vps", "self", 5),
        ("loopback", "127.0.0.1", None, "vps", "self", 5),
    ]),
    ("dev-kamino", "kamino", "server", "online", "Home server; runs the collector", [
        ("lan", "192.168.1.10", "3c:7c:3f:8a:11:02", "home", "arp", 8),
        ("ssh", "127.0.0.1", None, "vps", "ssh", 18),
    ]),
    ("dev-nas", "nas", "server", "online", "TrueNAS", [
        ("lan", "192.168.1.20", "00:11:32:6a:0c:41", "home", "arp", 35),
    ]),
    ("dev-macbook", "MacBook Pro 14", "laptop", "online", "Agent tunnel", [
        ("wifi", "192.168.1.31", "6e:2a:7d:44:10:9c", "home", "arp", 22),
        ("ssh", "127.0.0.1", None, "vps", "ssh", 31),
    ]),
    ("dev-iphone", "iPhone 15 Pro", "phone", "online", "Termius over 4G; intermittent", [
        ("wifi", "192.168.1.23", "9a:1f:3c:22:8b:01", "home", "arp", 12),
        ("cellular", "100.64.12.8", None, "other", "ssh", 41),
    ]),
    ("dev-pixel", "Pixel 8", "phone", "offline", "", [
        ("wifi", "192.168.1.24", "5a:11:22:33:44:55", "home", "arp", 7200),
    ]),
    ("dev-printer", "HP LaserJet M404", "printer", "online", "Scan-only", [
        ("lan", "192.168.1.44", "3c:52:82:1d:77:be", "home", "arp", 148),
    ]),
    ("dev-shelly-sala", "Shelly — Sala", "shelly", "online",
     "Gen2 · SNSW-001X16EU · fw 1.2.0", [
         ("wifi", "192.168.1.61", "84:cc:a8:3f:10:21", "home", "shelly", 61),
     ]),
    ("dev-shelly-quarto", "Shelly — Quarto", "shelly", "online",
     "Gen2 · SNSW-001X16EU · fw 1.2.0", [
         ("wifi", "192.168.1.62", "84:cc:a8:3f:10:22", "home", "shelly", 64),
     ]),
    ("dev-shelly-cozinha", "Shelly — Cozinha", "shelly", "online",
     "Gen2 · SNSW-001X16EU · fw 1.2.0", [
         ("wifi", "192.168.1.63", "84:cc:a8:3f:10:23", "home", "shelly", 58),
     ]),
    ("dev-shelly-escritorio", "Shelly — Escritório", "shelly", "offline",
     "Gen2 · SNSW-001X16EU · fw 1.2.0", [
         ("wifi", "192.168.1.64", "84:cc:a8:3f:10:24", "home", "shelly", 7240),
     ]),
    ("dev-backup", "backup", "vps", "offline", "Off-site VPS; agent silent", [
        ("public", "198.51.100.22", None, "vps", "agent", 259200),
    ]),
    ("dev-work-laptop", "work-laptop", "laptop", "offline", "", [
        ("wifi", "192.168.1.35", "2e:33:44:55:66:77", "home", "arp", 5400),
    ]),
    ("dev-pi", "raspberry-pi", "server", "online", "DNS", [
        ("lan", "192.168.1.50", "b8:27:eb:12:34:56", "home", "arp", 95),
    ]),
    ("dev-tv", "smart-tv", "iot", "online", "", [
        ("wifi", "192.168.1.70", "f0:18:98:aa:bb:cc", "home", "arp", 120),
    ]),
    ("dev-unknown", "192.168.1.77", "unknown", "offline",
     "Unclaimed; vendor lookup pending", [
         ("lan", "192.168.1.77", "aa:bb:cc:dd:ee:01", "home", "arp", 7200),
     ]),
]

KINDS = ["server", "laptop", "phone", "iot", "printer"]

SERVICES = [
    ("svc-hub-app", "dev-hub", "inventory", "127.0.0.1", 8742, None, "http", "/api/v1/health"),
    ("svc-hub-sshd", "dev-hub", "sshd", "0.0.0.0", 22, None, "tcp", None),
    ("svc-kamino-collector", "dev-kamino", "collector", "127.0.0.1", 9100, 20001, "http", "/scan"),
    ("svc-kamino-ssh", "dev-kamino", "ssh", "0.0.0.0", 22, None, "tcp", None),
    ("svc-nas-ui", "dev-nas", "web ui", "127.0.0.1", 5000, 20004, "http", "/"),
    ("svc-macbook-agent", "dev-macbook", "agent", "127.0.0.1", 9200, 20003, "http", "/inventory"),
    ("svc-iphone-ssh", "dev-iphone", "SSH (Termius)", "127.0.0.1", 22, 20002, "tcp", None),
    ("svc-backup-agent", "dev-backup", "agent", "127.0.0.1", 9200, 20005, "http", "/inventory"),
    ("svc-pi-dns", "dev-pi", "DNS", "127.0.0.1", 53, None, "tcp", None),
    ("svc-printer-web", "dev-printer", "web", "127.0.0.1", 80, None, "http", "/"),
]

FORWARDS = [
    ("fwd-kamino-collector", "dev-kamino", 20001, 9100, "up", 5, 1, 3600),
    ("fwd-iphone-ssh", "dev-iphone", 20002, 22, "up", 12, 1, 3600),
    ("fwd-macbook-agent", "dev-macbook", 20003, 9200, "up", 900, 1, 7200),
    ("fwd-nas-ui", "dev-nas", 20004, 5000, "up", 35, 1, 3600),
    ("fwd-backup-agent", "dev-backup", 20005, 9200, "up", 259200, 1, 86400),
    ("fwd-pi-dns", "dev-pi", 20006, 53, "down", None, 1, 3600),
    ("fwd-printer-web", "dev-printer", 20007, 80, "up", None, 1, 30),
]

SESSIONS = [
    ("sess-home", "pedro", "192.168.1.10", 4211, 5),
    ("sess-phone", "pedro", "100.64.12.8", 5120, 12),
    ("sess-nas", "pedro", "192.168.1.20", 3333, 35),
    ("sess-adhoc", "guest", "203.0.113.77", 7777, 3),
]

LISTENERS = [
    ("127.0.0.1", 20001, 4211, "pedro", "sess-home", 5),
    ("127.0.0.1", 20002, 5120, "pedro", "sess-phone", 12),
    ("127.0.0.1", 20004, 3333, "pedro", "sess-nas", 35),
    ("127.0.0.1", 20050, 7777, "guest", "sess-adhoc", 3),
]

COLLECTORS = [
    ("home", "Home collector", "collector", 60, 20, None),
    ("vps-self", "VPS self", "self", 60, 5, None),
    ("macbook-agent", "MacBook agent", "agent", 60, 240, "heartbeat delayed"),
]

SETTINGS = [
    ("online_threshold_s", "300"),
    ("scan_interval_s", "60"),
    ("history_days", "30"),
    ("demo_clock_offset_s", "0"),
    ("vps_host", "vps.local"),
    ("ssh_user", "pedro"),
    ("admin_user", "admin"),
]


def is_seeded(conn: sqlite3.Connection) -> bool:
    try:
        return conn.execute("SELECT COUNT(*) FROM devices").fetchone()[0] > 0
    except sqlite3.DatabaseError:
        return False


def _device_row(device_id: str, name: str, kind: str, state: str, notes: str) -> tuple:
    return (device_id, name, kind, notes, 0, state, ago(86400), now_iso())


def _interface_rows(device_id: str, specs: list[tuple]) -> list[tuple]:
    rows = []
    for order, (itype, ip, mac, segment, source, seconds) in enumerate(specs):
        rows.append((
            f"if-{device_id}-{order}-{itype}",
            device_id,
            normalize_mac(mac),
            ip,
            itype,
            segment,
            source,
            1.0,
            ago(seconds + 3600),
            ago(seconds),
        ))
    return rows


def seed(settings: Settings) -> dict:
    conn = db.connect_app_write(settings.app_db)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        if is_seeded(conn):
            return {"seeded": False, "devices": 0}
        conn.execute("BEGIN IMMEDIATE")
        for key, value in SETTINGS:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?,?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
        for device_id, name, kind, state, notes, specs in CORE_DEVICES:
            conn.execute(
                "INSERT INTO devices (id, name, kind, notes, ignored, state, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                _device_row(device_id, name, kind, state, notes),
            )
            conn.executemany(
                "INSERT INTO interfaces (id, device_id, mac, ip, network_type, segment, source, "
                "confidence, first_seen, last_seen) VALUES (?,?,?,?,?,?,?,?,?,?)",
                _interface_rows(device_id, specs),
            )
        for n in range(1, 105):
            device_id = f"dev-node-{n:03d}"
            online = n % 3 != 0
            last_seen_s = 10 + (n * 37 % 7200) if online else 400 + (n * 37 % 7200)
            conn.execute(
                "INSERT INTO devices (id, name, kind, notes, ignored, state, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                _device_row(device_id, f"atlas-node-{n:03d}", KINDS[(n - 1) % 5],
                            "online" if online else "offline", "Synthetic lab asset"),
            )
            conn.execute(
                "INSERT INTO interfaces (id, device_id, mac, ip, network_type, segment, source, "
                "confidence, first_seen, last_seen) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    f"if-{device_id}-0-lan", device_id,
                    f"02:00:00:00:00:{n:02x}", f"192.168.1.{99 + n}",
                    "lan", "home", "arp", 1.0, ago(last_seen_s + 3600), ago(last_seen_s),
                ),
            )
        for svc_id, device_id, name, host, port, vps_port, protocol, health in SERVICES:
            conn.execute(
                "INSERT INTO services (id, device_id, name, local_host, local_port, vps_port, "
                "protocol, health_path, enabled, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,1,?,?)",
                (svc_id, device_id, name, host, port, vps_port, protocol, health,
                 ago(86400), now_iso()),
            )
        for fwd_id, device_id, bind_port, target_port, desired, verified_ago, enabled, created_ago in FORWARDS:
            conn.execute(
                "INSERT INTO forwards (id, device_id, direction, bind_addr, bind_port, target_host, "
                "target_port, protocol, enabled, desired_state, last_verified_at, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    fwd_id, device_id, "remote", "127.0.0.1", bind_port, "127.0.0.1",
                    target_port, "tcp", enabled, desired,
                    ago(verified_ago) if verified_ago is not None else None,
                    ago(created_ago), now_iso(),
                ),
            )
        for session_id, user, source_ip, pid, seen_ago in SESSIONS:
            conn.execute(
                "INSERT INTO ssh_sessions (id, ssh_user, source_ip, pid, started_at, last_seen, raw) "
                "VALUES (?,?,?,?,?,?,?)",
                (session_id, user, source_ip, pid, ago(seen_ago + 7200), ago(seen_ago),
                 '{"seed":true}'),
            )
        for bind_addr, port, pid, user, session_id, observed_ago in LISTENERS:
            conn.execute(
                "INSERT INTO listeners (bind_addr, port, pid, ssh_user, session_id, observed_at) "
                "VALUES (?,?,?,?,?,?)",
                (bind_addr, port, pid, user, session_id, ago(observed_ago)),
            )
        for collector_id, name, kind, interval, seen_ago, error in COLLECTORS:
            conn.execute(
                "INSERT INTO collectors (id, name, kind, interval_s, last_seen_at, last_error, created_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (collector_id, name, kind, interval, ago(seen_ago), error, ago(86400)),
            )
        home_hash = hashlib.sha256(b"home-demo-token").hexdigest()
        agent_hash = hashlib.sha256(b"agent-demo-token").hexdigest()
        conn.execute(
            "INSERT INTO device_credentials (id, device_id, kind, identifier, secret_hash, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (new_ulid(), "dev-kamino", "ingest_token", "home", home_hash, now_iso()),
        )
        conn.execute(
            "INSERT INTO device_credentials (id, device_id, kind, identifier, secret_hash, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (new_ulid(), "dev-macbook", "ingest_token", "macbook-agent", agent_hash, now_iso()),
        )
        seeded_events = [
            ("dev-iphone", "online", 7200),
            ("dev-shelly-escritorio", "offline", 7200),
            ("dev-backup", "offline", 259200),
            ("dev-pixel", "offline", 7200),
        ]
        for device_id, event_type, seconds in seeded_events:
            conn.execute(
                "INSERT INTO events (device_id, event_type, at, detail) VALUES (?,?,?,?)",
                (device_id, event_type, ago(seconds),
                 '{"source":"seed","to":"%s"}' % event_type),
            )
        conn.execute(
            "INSERT INTO audit (at, actor, action, entity, before, after) VALUES (?,?,?,?,?,?)",
            (now_iso(), "system", "seed", "database", None,
             '{"devices":120,"interfaces":124,"forwards":7,"listeners":4}'),
        )
        conn.commit()
        return {"seeded": True, "devices": 120}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
