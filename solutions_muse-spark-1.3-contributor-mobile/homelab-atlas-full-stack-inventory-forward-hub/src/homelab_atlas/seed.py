"""Demo seed.

Only called by the offline ``seed`` command (or the Docker entry command).
Seeding is a no-op when the library already contains devices, so it is safe to
run repeatedly.
"""

from __future__ import annotations

import hashlib
from datetime import timedelta

from homelab_atlas.core.ids import ulid
from homelab_atlas.core.time import iso, utc_now
from homelab_atlas.log import info

CORE_DEVICES = [
    ("dev-hub", "hub", "vps", "online", "Public VPS; hosts the hub"),
    ("dev-kamino", "kamino", "server", "online", "Home server; runs the collector"),
    ("dev-nas", "nas", "server", "online", "TrueNAS"),
    ("dev-macbook", "MacBook Pro 14", "laptop", "online", "Agent tunnel"),
    ("dev-iphone", "iPhone 15 Pro", "phone", "online", "Termius over 4G; intermittent"),
    ("dev-pixel", "Pixel 8", "phone", "offline", ""),
    ("dev-printer", "HP LaserJet M404", "printer", "online", "Scan-only"),
    ("dev-shelly-sala", "Shelly — Sala", "shelly", "online", "Gen2 · SNSW-001X16EU · fw 1.2.0"),
    ("dev-shelly-quarto", "Shelly — Quarto", "shelly", "online", "Gen2 · SNSW-001X16EU · fw 1.2.0"),
    ("dev-shelly-cozinha", "Shelly — Cozinha", "shelly", "online", "Gen2 · SNSW-001X16EU · fw 1.2.0"),
    ("dev-shelly-escritorio", "Shelly — Escritório", "shelly", "offline", "Gen2 · SNSW-001X16EU · fw 1.2.0"),
    ("dev-backup", "backup", "vps", "offline", "Off-site VPS; agent silent"),
    ("dev-work-laptop", "work-laptop", "laptop", "offline", ""),
    ("dev-pi", "raspberry-pi", "server", "online", "DNS"),
    ("dev-tv", "smart-tv", "iot", "online", ""),
    ("dev-unknown", "192.168.1.77", "unknown", "offline", "Unclaimed; vendor lookup pending"),
]

# (device, network_type, ip, mac, segment, source, seconds_ago)
CORE_INTERFACES = [
    ("dev-hub", "public", "203.0.113.10", None, "vps", "self", 5),
    ("dev-hub", "loopback", "127.0.0.1", None, "vps", "self", 5),
    ("dev-kamino", "lan", "192.168.1.10", "3c:7c:3f:8a:11:02", "home", "arp", 8),
    ("dev-kamino", "ssh", "127.0.0.1", None, "vps", "ssh", 18),
    ("dev-nas", "lan", "192.168.1.20", "00:11:32:6a:0c:41", "home", "arp", 35),
    ("dev-macbook", "wifi", "192.168.1.31", "6e:2a:7d:44:10:9c", "home", "arp", 22),
    ("dev-macbook", "ssh", "127.0.0.1", None, "vps", "ssh", 31),
    ("dev-iphone", "wifi", "192.168.1.23", "9a:1f:3c:22:8b:01", "home", "arp", 12),
    ("dev-iphone", "cellular", "100.64.12.8", None, "other", "ssh", 41),
    ("dev-pixel", "wifi", "192.168.1.24", "5a:11:22:33:44:55", "home", "arp", 7200),
    ("dev-printer", "lan", "192.168.1.44", "3c:52:82:1d:77:be", "home", "arp", 148),
    ("dev-shelly-sala", "wifi", "192.168.1.61", "84:cc:a8:3f:10:21", "home", "shelly", 61),
    ("dev-shelly-quarto", "wifi", "192.168.1.62", "84:cc:a8:3f:10:22", "home", "shelly", 64),
    ("dev-shelly-cozinha", "wifi", "192.168.1.63", "84:cc:a8:3f:10:23", "home", "shelly", 58),
    ("dev-shelly-escritorio", "wifi", "192.168.1.64", "84:cc:a8:3f:10:24", "home", "shelly", 7240),
    ("dev-backup", "public", "198.51.100.22", None, "vps", "agent", 259200),
    ("dev-work-laptop", "wifi", "192.168.1.35", "2e:33:44:55:66:77", "home", "arp", 5400),
    ("dev-pi", "lan", "192.168.1.50", "b8:27:eb:12:34:56", "home", "arp", 95),
    ("dev-tv", "wifi", "192.168.1.70", "f0:18:98:aa:bb:cc", "home", "arp", 120),
    ("dev-unknown", "lan", "192.168.1.77", "aa:bb:cc:dd:ee:01", "home", "arp", 7200),
]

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
    ("fwd-kamino-collector", "dev-kamino", 20001, "127.0.0.1", 9100, "up", 5),
    ("fwd-iphone-ssh", "dev-iphone", 20002, "127.0.0.1", 22, "up", 12),
    ("fwd-macbook-agent", "dev-macbook", 20003, "127.0.0.1", 9200, "up", 15 * 60),
    ("fwd-nas-ui", "dev-nas", 20004, "127.0.0.1", 5000, "up", 35),
    ("fwd-backup-agent", "dev-backup", 20005, "127.0.0.1", 9200, "up", 3 * 24 * 3600),
    ("fwd-pi-dns", "dev-pi", 20006, "127.0.0.1", 53, "down", None),
    ("fwd-printer-web", "dev-printer", 20007, "127.0.0.1", 80, "up", None),
]

SESSIONS = [
    ("sess-home", "pedro", "192.168.1.10", 4211, 2 * 3600, 5),
    ("sess-phone", "pedro", "100.64.12.8", 5120, 90 * 60, 12),
    ("sess-nas", "pedro", "192.168.1.20", 3333, 3 * 3600, 35),
    ("sess-adhoc", "guest", "203.0.113.77", 7777, 4 * 60, 3),
]

LISTENERS = [
    ("127.0.0.1", 20001, "sess-home", "pedro", 4211, 5),
    ("127.0.0.1", 20002, "sess-phone", "pedro", 5120, 12),
    ("127.0.0.1", 20004, "sess-nas", "pedro", 3333, 35),
    ("127.0.0.1", 20050, "sess-adhoc", "guest", 7777, 3),
]

COLLECTORS = [
    ("home", "home", "collector", 60, 20),
    ("vps-self", "vps self", "self", 60, 5),
    ("macbook-agent", "MacBook agent", "agent", 60, 240),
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

DEMO_TOKENS = {
    "home-demo-token": ("dev-kamino", "home"),
    "agent-demo-token": ("dev-macbook", "macbook-agent"),
}


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _ago(now, seconds: int) -> str:
    return iso(now - timedelta(seconds=seconds))


def is_empty(conn) -> bool:
    row = conn.execute("SELECT COUNT(*) AS n FROM devices").fetchone()
    return int(row["n"]) == 0


def seed_if_empty(conn) -> dict | None:
    if not is_empty(conn):
        return None
    now = utc_now()
    created = _ago(now, 30 * 24 * 3600)
    first = _ago(now, 7 * 24 * 3600)

    for device_id, name, kind, state, notes in CORE_DEVICES:
        conn.execute(
            "INSERT INTO devices(id, name, kind, notes, ignored, state, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 0, ?, ?, ?)",
            (device_id, name, kind, notes, state, created, iso(now)),
        )

    for device_id, network_type, ip, mac, segment, source, seconds in CORE_INTERFACES:
        conn.execute(
            "INSERT INTO interfaces(id, device_id, mac, ip, network_type, segment, source, "
            "confidence, first_seen, last_seen) VALUES (?, ?, ?, ?, ?, ?, ?, 1.0, ?, ?)",
            (
                f"ifc-{device_id}-{network_type}",
                device_id,
                mac,
                ip,
                network_type,
                segment,
                source,
                first,
                _ago(now, seconds),
            ),
        )

    kinds = ["server", "laptop", "phone", "iot", "printer"]
    for n in range(1, 105):
        device_id = f"dev-node-{n:03d}"
        online = n % 3 != 0
        seconds = (10 + (n * 37 % 7200)) if online else (400 + (n * 37 % 7200))
        conn.execute(
            "INSERT INTO devices(id, name, kind, notes, ignored, state, created_at, updated_at) "
            "VALUES (?, ?, ?, 'Synthetic lab asset', 0, ?, ?, ?)",
            (
                device_id,
                f"atlas-node-{n:03d}",
                kinds[(n - 1) % 5],
                "online" if online else "offline",
                created,
                iso(now),
            ),
        )
        conn.execute(
            "INSERT INTO interfaces(id, device_id, mac, ip, network_type, segment, source, "
            "confidence, first_seen, last_seen) VALUES (?, ?, ?, ?, 'lan', 'home', 'arp', 1.0, ?, ?)",
            (
                f"ifc-{device_id}-lan",
                device_id,
                f"02:00:00:00:00:{n:02x}",
                f"192.168.1.{99 + n}",
                first,
                _ago(now, seconds),
            ),
        )

    for sid, device_id, name, local_host, local_port, vps_port, protocol, health in SERVICES:
        conn.execute(
            "INSERT INTO services(id, device_id, name, local_host, local_port, vps_port, "
            "protocol, health_path, enabled, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
            (sid, device_id, name, local_host, local_port, vps_port, protocol, health, created, iso(now)),
        )

    for fid, device_id, bind_port, target_host, target_port, desired, verified_ago in FORWARDS:
        if fid == "fwd-printer-web":
            fwd_created = _ago(now, 30)
            last_verified = None
        else:
            fwd_created = _ago(now, 14 * 24 * 3600)
            last_verified = _ago(now, verified_ago) if verified_ago is not None else None
        conn.execute(
            "INSERT INTO forwards(id, device_id, direction, bind_addr, bind_port, target_host, "
            "target_port, protocol, enabled, desired_state, last_verified_at, created_at, updated_at) "
            "VALUES (?, ?, 'remote', '127.0.0.1', ?, ?, ?, 'tcp', 1, ?, ?, ?, ?)",
            (
                fid,
                device_id,
                bind_port,
                target_host,
                target_port,
                desired,
                last_verified,
                fwd_created,
                iso(now),
            ),
        )

    for sid, user, source, pid, started_ago, seen_ago in SESSIONS:
        conn.execute(
            "INSERT INTO ssh_sessions(id, ssh_user, source_ip, pid, started_at, last_seen, raw) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (sid, user, source, pid, _ago(now, started_ago), _ago(now, seen_ago), None),
        )

    for bind, port, session_id, user, pid, seen_ago in LISTENERS:
        conn.execute(
            "INSERT INTO listeners(bind_addr, port, pid, ssh_user, session_id, observed_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (bind, port, pid, user, session_id, _ago(now, seen_ago)),
        )

    for cid, name, kind, interval, seen_ago in COLLECTORS:
        conn.execute(
            "INSERT INTO collectors(id, name, kind, interval_s, last_seen_at, last_error, created_at) "
            "VALUES (?, ?, ?, ?, ?, NULL, ?)",
            (cid, name, kind, interval, _ago(now, seen_ago), created),
        )

    for key, value in SETTINGS.items():
        conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (key, value))

    for token, (device_id, identifier) in DEMO_TOKENS.items():
        conn.execute(
            "INSERT INTO device_credentials(id, device_id, kind, identifier, secret_hash, created_at) "
            "VALUES (?, ?, 'ingest_token', ?, ?, ?)",
            (f"cred-{identifier}", device_id, identifier, _token_hash(token), created),
        )

    conn.execute(
        "INSERT INTO events(device_id, event_type, at, detail) VALUES (?, 'online', ?, NULL)",
        ("dev-kamino", _ago(now, 2 * 3600)),
    )
    conn.execute(
        "INSERT INTO events(device_id, event_type, at, detail) VALUES (?, 'forward_verified', ?, ?)",
        (
            "dev-kamino",
            _ago(now, 5),
            '{"forwardId":"fwd-kamino-collector","status":"active","listener":true}',
        ),
    )
    conn.execute(
        "INSERT INTO events(device_id, event_type, at, detail) VALUES (?, 'online', ?, NULL)",
        ("dev-iphone", _ago(now, 2 * 3600)),
    )
    conn.execute(
        "INSERT INTO events(device_id, event_type, at, detail) VALUES (?, 'offline', ?, NULL)",
        ("dev-shelly-escritorio", _ago(now, 2 * 3600)),
    )
    conn.execute(
        "INSERT INTO events(device_id, event_type, at, detail) VALUES (?, 'offline', ?, NULL)",
        ("dev-backup", _ago(now, 3 * 24 * 3600)),
    )
    conn.execute(
        "INSERT INTO events(device_id, event_type, at, detail) VALUES (?, 'offline', ?, NULL)",
        ("dev-pixel", _ago(now, 2 * 3600)),
    )

    conn.execute(
        "INSERT INTO audit(at, actor, action, entity, before, after) VALUES (?, 'seed', 'seed', "
        "'library', NULL, ?)",
        (
            iso(now),
            '{"devices":120,"services":10,"forwards":7,"listeners":4,"collectors":3}',
        ),
    )
    conn.commit()
    info("seeded library", devices=120, services=len(SERVICES), forwards=len(FORWARDS))
    return {
        "devices": 120,
        "services": len(SERVICES),
        "forwards": len(FORWARDS),
        "listeners": len(LISTENERS),
        "collectors": len(COLLECTORS),
    }
