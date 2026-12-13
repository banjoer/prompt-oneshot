"""Deterministic demo seed. Idempotent: does nothing when devices exist."""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta

from homelab_atlas.core.time import iso, utc_now_ms

HOME_TOKENS = {"home": "home-demo-token", "dev-macbook": "agent-demo-token"}


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _ago(now, seconds: float) -> str:
    return iso(now - timedelta(seconds=seconds))


CORE_DEVICES = [
    # id, name, kind, state, notes, [(type, ip, mac, segment, source, age)]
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
    ("dev-shelly-sala", "Shelly — Sala", "shelly", "online", "Gen2 · SNSW-001X16EU · fw 1.2.0", [
        ("wifi", "192.168.1.61", "84:cc:a8:3f:10:21", "home", "shelly", 61),
    ]),
    ("dev-shelly-quarto", "Shelly — Quarto", "shelly", "online", "Gen2 · SNSW-001X16EU · fw 1.2.0", [
        ("wifi", "192.168.1.62", "84:cc:a8:3f:10:22", "home", "shelly", 64),
    ]),
    ("dev-shelly-cozinha", "Shelly — Cozinha", "shelly", "online", "Gen2 · SNSW-001X16EU · fw 1.2.0", [
        ("wifi", "192.168.1.63", "84:cc:a8:3f:10:23", "home", "shelly", 58),
    ]),
    ("dev-shelly-escritorio", "Shelly — Escritório", "shelly", "offline", "Gen2 · SNSW-001X16EU · fw 1.2.0", [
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
    ("dev-unknown", "192.168.1.77", "unknown", "offline", "Unclaimed; vendor lookup pending", [
        ("lan", "192.168.1.77", "aa:bb:cc:dd:ee:01", "home", "arp", 7200),
    ]),
]

SYNTHETIC_KINDS = ["server", "laptop", "phone", "iot", "printer"]

SERVICES = [
    # id, device, name, local_host, local_port, vps_port, protocol, health_path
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
    # id, device, bind_port, target_port, desired, enabled, verified_age (None = never)
    ("fwd-kamino-collector", "dev-kamino", 20001, 9100, "up", 1, 5, 60 * 60 * 24 * 30),
    ("fwd-iphone-ssh", "dev-iphone", 20002, 22, "up", 1, 12, 60 * 60 * 24 * 30),
    ("fwd-macbook-agent", "dev-macbook", 20003, 9200, "up", 1, 900, 60 * 60 * 24 * 30),
    ("fwd-nas-ui", "dev-nas", 20004, 5000, "up", 1, 35, 60 * 60 * 24 * 30),
    ("fwd-backup-agent", "dev-backup", 20005, 9200, "up", 1, 259200, 60 * 60 * 24 * 30),
    ("fwd-pi-dns", "dev-pi", 20006, 53, "down", 1, 3600, 60 * 60 * 24 * 30),
    ("fwd-printer-web", "dev-printer", 20007, 80, "up", 1, None, 30),
]

SESSIONS = [
    # id, user, source_ip, pid, started_age
    ("sess-home", "pedro", "192.168.1.10", 4211, 7200),
    ("sess-phone", "pedro", "100.64.12.8", 5120, 5400),
    ("sess-nas", "pedro", "192.168.1.20", 3333, 10800),
    ("sess-adhoc", "guest", "203.0.113.77", 7777, 600),
]

LISTENERS = [
    ("127.0.0.1", 20001, 4211, "pedro", "sess-home", 5),
    ("127.0.0.1", 20002, 5120, "pedro", "sess-phone", 12),
    ("127.0.0.1", 20004, 3333, "pedro", "sess-nas", 35),
    ("127.0.0.1", 20050, 7777, "guest", "sess-adhoc", 3),
]

COLLECTORS = [
    ("home", "Home collector", "collector", 60, 20, None),
    ("vps-self", "VPS self-collector", "self", 60, 5, None),
    ("macbook-agent", "MacBook agent", "agent", 60, 240, None),
]

SETTINGS = {
    "online_threshold_s": "300",
    "scan_interval_s": "60",
    "history_days": "30",
    "demo_clock_offset_s": "0",
    "vps_host": "vps.local",
    "ssh_user": "pedro",
    "admin_user": "admin",
}


def seed(conn, *, vps_host: str = "vps.local", ssh_user: str = "pedro") -> bool:
    """Seed an empty database. Returns False when data already exists."""
    existing = conn.execute("SELECT COUNT(*) AS n FROM devices").fetchone()["n"]
    if existing:
        return False

    now = utc_now_ms()
    now_iso = iso(now)
    settings = dict(SETTINGS)
    settings["vps_host"] = vps_host
    settings["ssh_user"] = ssh_user

    created = _ago(now, 60 * 60 * 24 * 30)

    for device_id, name, kind, state, notes, ifaces in CORE_DEVICES:
        conn.execute(
            "INSERT INTO devices(id, name, kind, notes, ignored, state, created_at, updated_at)"
            " VALUES(?, ?, ?, ?, 0, ?, ?, ?)",
            (device_id, name, kind, notes, state, created, now_iso),
        )
        for index, (ntype, ip, mac, segment, source, age) in enumerate(ifaces):
            conn.execute(
                "INSERT INTO interfaces(id, device_id, mac, ip, network_type, segment, source,"
                " confidence, first_seen, last_seen) VALUES(?, ?, ?, ?, ?, ?, ?, 1.0, ?, ?)",
                (
                    f"if-{device_id}-{index}",
                    device_id,
                    mac,
                    ip,
                    ntype,
                    segment,
                    source,
                    _ago(now, age + 3600),
                    _ago(now, age),
                ),
            )

    for n in range(1, 105):
        device_id = f"dev-node-{n:03d}"
        kind = SYNTHETIC_KINDS[(n - 1) % 5]
        state = "online" if n % 3 != 0 else "offline"
        age = (10 + (n * 37 % 7200)) if state == "online" else (400 + (n * 37 % 7200))
        conn.execute(
            "INSERT INTO devices(id, name, kind, notes, ignored, state, created_at, updated_at)"
            " VALUES(?, ?, ?, ?, 0, ?, ?, ?)",
            (device_id, f"atlas-node-{n:03d}", kind, "Synthetic lab asset", state, created, now_iso),
        )
        conn.execute(
            "INSERT INTO interfaces(id, device_id, mac, ip, network_type, segment, source,"
            " confidence, first_seen, last_seen) VALUES(?, ?, ?, ?, 'lan', 'home', 'arp', 1.0, ?, ?)",
            (
                f"if-{device_id}-0",
                device_id,
                f"02:00:00:00:00:{n:02x}",
                f"192.168.1.{99 + n}",
                _ago(now, age + 3600),
                _ago(now, age),
            ),
        )

    for svc_id, device_id, name, local_host, local_port, vps_port, protocol, health in SERVICES:
        conn.execute(
            "INSERT INTO services(id, device_id, name, local_host, local_port, vps_port,"
            " protocol, health_path, enabled, created_at, updated_at)"
            " VALUES(?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
            (svc_id, device_id, name, local_host, local_port, vps_port, protocol, health, created, now_iso),
        )

    for session_id, user, source_ip, pid, started_age in SESSIONS:
        conn.execute(
            "INSERT INTO ssh_sessions(id, ssh_user, source_ip, pid, started_at, last_seen, raw)"
            " VALUES(?, ?, ?, ?, ?, ?, ?)",
            (
                session_id,
                user,
                source_ip,
                pid,
                _ago(now, started_age),
                _ago(now, 5),
                json.dumps({"source": "seed", "session": session_id}),
            ),
        )

    for fwd_id, device_id, bind_port, target_port, desired, enabled, verified_age, created_age in FORWARDS:
        conn.execute(
            "INSERT INTO forwards(id, device_id, direction, bind_addr, bind_port, target_host,"
            " target_port, protocol, enabled, desired_state, last_verified_at, created_at, updated_at)"
            " VALUES(?, ?, 'remote', '127.0.0.1', ?, '127.0.0.1', ?, 'tcp', ?, ?, ?, ?, ?)",
            (
                fwd_id,
                device_id,
                bind_port,
                target_port,
                enabled,
                desired,
                _ago(now, verified_age) if verified_age is not None else None,
                _ago(now, created_age),
                now_iso,
            ),
        )

    for bind_addr, port, pid, user, session_id, age in LISTENERS:
        conn.execute(
            "INSERT INTO listeners(bind_addr, port, pid, ssh_user, session_id, observed_at)"
            " VALUES(?, ?, ?, ?, ?, ?)",
            (bind_addr, port, pid, user, session_id, _ago(now, age)),
        )

    for collector_id, name, kind, interval, seen_age, error in COLLECTORS:
        conn.execute(
            "INSERT INTO collectors(id, name, kind, interval_s, last_seen_at, last_error, created_at)"
            " VALUES(?, ?, ?, ?, ?, ?, ?)",
            (collector_id, name, kind, interval, _ago(now, seen_age), error, created),
        )

    for key, value in settings.items():
        conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    home_hash = token_hash(HOME_TOKENS["home"])
    agent_hash = token_hash(HOME_TOKENS["dev-macbook"])
    conn.execute(
        "INSERT INTO device_credentials(id, device_id, kind, identifier, secret_hash, created_at)"
        " VALUES('cred-home', 'dev-kamino', 'ingest_token', 'home', ?, ?)",
        (home_hash, created),
    )
    conn.execute(
        "INSERT INTO device_credentials(id, device_id, kind, identifier, secret_hash, created_at)"
        " VALUES('cred-agent', 'dev-macbook', 'ingest_token', 'dev-macbook', ?, ?)",
        (agent_hash, created),
    )

    seed_events = [
        ("dev-kamino", "online", 300),
        ("dev-iphone", "online", 7200),
        ("dev-shelly-escritorio", "offline", 7200),
        ("dev-backup", "offline", 259200),
        ("dev-pixel", "offline", 7200),
    ]
    for device_id, event_type, age in seed_events:
        conn.execute(
            "INSERT INTO events(device_id, event_type, at, detail) VALUES(?, ?, ?, ?)",
            (device_id, event_type, _ago(now, age), json.dumps({"reason": "seed"})),
        )

    conn.execute(
        "INSERT INTO audit(at, actor, action, entity, before, after) VALUES(?, ?, ?, ?, NULL, ?)",
        (
            now_iso,
            "system",
            "seed",
            "library",
            json.dumps(
                {
                    "devices": len(CORE_DEVICES) + 104,
                    "forwards": len(FORWARDS),
                    "listeners": len(LISTENERS),
                    "collectors": len(COLLECTORS),
                }
            ),
        ),
    )
    return True
