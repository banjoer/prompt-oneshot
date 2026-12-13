"""Deterministic demo seed: 120 devices, forwards, listeners, collectors, audit."""

from __future__ import annotations

import hashlib
import json
import sqlite3

from .core.ids import new_ulid
from .core.time import iso_now, seconds_ago
from .settings import Settings
from .store.db import connect_write, set_mode
from .store.migrations import migrate_all
from .broker.topology import ensure_topology

CORE_DEVICES = [
    # id, name, kind, state, interfaces, notes
    (
        "dev-hub",
        "hub",
        "vps",
        "online",
        [("public", "203.0.113.10", None, "vps", "self", 5), ("loopback", "127.0.0.1", None, "vps", "self", 5)],
        "Public VPS; hosts the hub",
    ),
    (
        "dev-kamino",
        "kamino",
        "server",
        "online",
        [
            ("lan", "192.168.1.10", "3c:7c:3f:8a:11:02", "home", "arp", 8),
            ("ssh", "127.0.0.1", None, "vps", "ssh", 18),
        ],
        "Home server; runs the collector",
    ),
    (
        "dev-nas",
        "nas",
        "server",
        "online",
        [("lan", "192.168.1.20", "00:11:32:6a:0c:41", "home", "arp", 35)],
        "TrueNAS",
    ),
    (
        "dev-macbook",
        "MacBook Pro 14",
        "laptop",
        "online",
        [
            ("wifi", "192.168.1.31", "6e:2a:7d:44:10:9c", "home", "arp", 22),
            ("ssh", "127.0.0.1", None, "vps", "ssh", 31),
        ],
        "Agent tunnel",
    ),
    (
        "dev-iphone",
        "iPhone 15 Pro",
        "phone",
        "online",
        [
            ("wifi", "192.168.1.23", "9a:1f:3c:22:8b:01", "home", "arp", 12),
            ("cellular", "100.64.12.8", None, "other", "ssh", 41),
        ],
        "Termius over 4G; intermittent",
    ),
    (
        "dev-pixel",
        "Pixel 8",
        "phone",
        "offline",
        [("wifi", "192.168.1.24", "5a:11:22:33:44:55", "home", "arp", 7200)],
        "",
    ),
    (
        "dev-printer",
        "HP LaserJet M404",
        "printer",
        "online",
        [("lan", "192.168.1.44", "3c:52:82:1d:77:be", "home", "arp", 148)],
        "Scan-only",
    ),
    (
        "dev-shelly-sala",
        "Shelly — Sala",
        "shelly",
        "online",
        [("wifi", "192.168.1.61", "84:cc:a8:3f:10:21", "home", "shelly", 61)],
        "Gen2 · SNSW-001X16EU · fw 1.2.0",
    ),
    (
        "dev-shelly-quarto",
        "Shelly — Quarto",
        "shelly",
        "online",
        [("wifi", "192.168.1.62", "84:cc:a8:3f:10:22", "home", "shelly", 64)],
        "Gen2 · SNSW-001X16EU · fw 1.2.0",
    ),
    (
        "dev-shelly-cozinha",
        "Shelly — Cozinha",
        "shelly",
        "online",
        [("wifi", "192.168.1.63", "84:cc:a8:3f:10:23", "home", "shelly", 58)],
        "Gen2 · SNSW-001X16EU · fw 1.2.0",
    ),
    (
        "dev-shelly-escritorio",
        "Shelly — Escritório",
        "shelly",
        "offline",
        [("wifi", "192.168.1.64", "84:cc:a8:3f:10:24", "home", "shelly", 7240)],
        "Gen2 · SNSW-001X16EU · fw 1.2.0",
    ),
    (
        "dev-backup",
        "backup",
        "vps",
        "offline",
        [("public", "198.51.100.22", None, "vps", "agent", 259200)],
        "Off-site VPS; agent silent",
    ),
    (
        "dev-work-laptop",
        "work-laptop",
        "laptop",
        "offline",
        [("wifi", "192.168.1.35", "2e:33:44:55:66:77", "home", "arp", 5400)],
        "",
    ),
    (
        "dev-pi",
        "raspberry-pi",
        "server",
        "online",
        [("lan", "192.168.1.50", "b8:27:eb:12:34:56", "home", "arp", 95)],
        "DNS",
    ),
    (
        "dev-tv",
        "smart-tv",
        "iot",
        "online",
        [("wifi", "192.168.1.70", "f0:18:98:aa:bb:cc", "home", "arp", 120)],
        "",
    ),
    (
        "dev-unknown",
        "192.168.1.77",
        "unknown",
        "offline",
        [("lan", "192.168.1.77", "aa:bb:cc:dd:ee:01", "home", "arp", 7200)],
        "Unclaimed; vendor lookup pending",
    ),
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
    # id, device, bind_port, target_host, target_port, protocol, desired, created_ago, verified_ago
    ("fwd-kamino-collector", "dev-kamino", 20001, "127.0.0.1", 9100, "http", "up", 172800, 5),
    ("fwd-iphone-ssh", "dev-iphone", 20002, "127.0.0.1", 22, "tcp", "up", 172800, 12),
    ("fwd-macbook-agent", "dev-macbook", 20003, "127.0.0.1", 9200, "http", "up", 172800, 900),
    ("fwd-nas-ui", "dev-nas", 20004, "127.0.0.1", 5000, "http", "up", 172800, 35),
    ("fwd-backup-agent", "dev-backup", 20005, "127.0.0.1", 9200, "http", "up", 259200, 259200),
    ("fwd-pi-dns", "dev-pi", 20006, "127.0.0.1", 53, "tcp", "down", 172800, None),
    ("fwd-printer-web", "dev-printer", 20007, "127.0.0.1", 80, "http", "up", 30, None),
]

SESSIONS = [
    ("sess-home", "pedro", "192.168.1.10", 4211, 3600, 5),
    ("sess-phone", "pedro", "100.64.12.8", 5120, 3600, 12),
    ("sess-nas", "pedro", "192.168.1.20", 3333, 3600, 35),
    ("sess-adhoc", "guest", "203.0.113.77", 7777, 600, 3),
]

LISTENERS = [
    ("127.0.0.1", 20001, 4211, "pedro", "sess-home", 5),
    ("127.0.0.1", 20002, 5120, "pedro", "sess-phone", 12),
    ("127.0.0.1", 20004, 3333, "pedro", "sess-nas", 35),
    ("127.0.0.1", 20050, 7777, "guest", "sess-adhoc", 3),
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

EVENTS = [
    ("dev-kamino", "online", 2700, "kamino came online after the morning reboot"),
    ("dev-iphone", "online", 7200, "iPhone came online over Wi-Fi"),
    ("dev-shelly-escritorio", "offline", 7200, "Shelly Escritório went offline"),
    ("dev-backup", "offline", 259200, "Off-site VPS agent went silent"),
    ("dev-pixel", "offline", 7200, "Pixel stopped responding"),
]


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def already_seeded(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT COUNT(*) AS n FROM devices").fetchone()
    return int(row["n"]) > 0


def seed(settings: Settings) -> dict[str, object]:
    settings.library_root.mkdir(parents=True, exist_ok=True)
    migrate_all(settings)
    conn = connect_write(settings.app_db)
    try:
        if already_seeded(conn):
            return {"seeded": False, "devices": conn.execute("SELECT COUNT(*) AS n FROM devices").fetchone()["n"]}
        conn.execute("BEGIN IMMEDIATE")
        try:
            result = _seed_all(conn, settings)
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    set_mode(settings.app_db)
    for suffix in ("-wal", "-shm"):
        set_mode(settings.app_db.with_name(settings.app_db.name + suffix))
    jobs = connect_write(settings.jobs_db)
    try:
        ensure_topology(jobs)
    finally:
        jobs.close()
    return {"seeded": True, **result}


def _seed_all(conn: sqlite3.Connection, settings: Settings) -> dict[str, object]:
    now = iso_now()
    created_base = seconds_ago(30 * 86400)
    devices = list(CORE_DEVICES)
    for n in range(1, 105):
        device_id = f"dev-node-{n:03d}"
        kind = ["server", "laptop", "phone", "iot", "printer"][(n - 1) % 5]
        state = "online" if n % 3 != 0 else "offline"
        age = 10 + (n * 37 % 7200) if state == "online" else 400 + (n * 37 % 7200)
        devices.append(
            (
                device_id,
                f"atlas-node-{n:03d}",
                kind,
                state,
                [("lan", f"192.168.1.{99 + n}", f"02:00:00:00:00:{n:02x}", "home", "arp", age)],
                "Synthetic lab asset",
            )
        )

    for index, (device_id, name, kind, state, interfaces, notes) in enumerate(devices):
        conn.execute(
            "INSERT INTO devices(id, name, kind, notes, ignored, state, created_at, updated_at) "
            "VALUES (?,?,?,?,0,?,?,?)",
            (device_id, name, kind, notes, state, created_base, now),
        )
        for slot, (network_type, ip, mac, segment, source, age) in enumerate(interfaces, start=1):
            conn.execute(
                "INSERT INTO interfaces(id, device_id, mac, ip, network_type, segment, source, "
                "confidence, first_seen, last_seen) VALUES (?,?,?,?,?,?,?,1.0,?,?)",
                (
                    f"if-{device_id}-{slot}",
                    device_id,
                    mac,
                    ip,
                    network_type,
                    segment,
                    source,
                    seconds_ago(max(age, 3600)),
                    seconds_ago(age),
                ),
            )

    for svc in SERVICES:
        svc_id, device_id, name, local_host, local_port, vps_port, protocol, health_path = svc
        conn.execute(
            "INSERT INTO services(id, device_id, name, local_host, local_port, vps_port, protocol, "
            "health_path, enabled, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,1,?,?)",
            (svc_id, device_id, name, local_host, local_port, vps_port, protocol, health_path, created_base, now),
        )

    for (
        forward_id,
        device_id,
        bind_port,
        target_host,
        target_port,
        protocol,
        desired,
        created_ago,
        verified_ago,
    ) in FORWARDS:
        conn.execute(
            "INSERT INTO forwards(id, device_id, direction, bind_addr, bind_port, target_host, "
            "target_port, protocol, enabled, desired_state, last_verified_at, created_at, updated_at) "
            "VALUES (?,?,'remote','127.0.0.1',?,?,?,?,1,?,?,?,?)",
            (
                forward_id,
                device_id,
                bind_port,
                target_host,
                target_port,
                protocol,
                desired,
                seconds_ago(verified_ago) if verified_ago is not None else None,
                seconds_ago(created_ago),
                now,
            ),
        )

    for session_id, ssh_user, source_ip, pid, started_ago, seen_ago in SESSIONS:
        conn.execute(
            "INSERT INTO ssh_sessions(id, ssh_user, source_ip, pid, started_at, last_seen, raw) "
            "VALUES (?,?,?,?,?,?,NULL)",
            (session_id, ssh_user, source_ip, pid, seconds_ago(started_ago), seconds_ago(seen_ago)),
        )

    for bind_addr, port, pid, ssh_user, session_id, age in LISTENERS:
        conn.execute(
            "INSERT INTO listeners(bind_addr, port, pid, ssh_user, session_id, observed_at) "
            "VALUES (?,?,?,?,?,?)",
            (bind_addr, port, pid, ssh_user, session_id, seconds_ago(age)),
        )

    collectors = [
        ("home", "home collector", "collector", 60, 20, None),
        ("vps-self", "VPS self-collector", "self", 60, 5, None),
        ("macbook-agent", "MacBook agent", "agent", 60, 240, None),
    ]
    for collector_id, name, kind, interval_s, age, last_error in collectors:
        conn.execute(
            "INSERT INTO collectors(id, name, kind, interval_s, last_seen_at, last_error, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (collector_id, name, kind, interval_s, seconds_ago(age), last_error, created_base),
        )

    conn.execute(
        "INSERT INTO device_credentials(id, device_id, kind, identifier, secret_hash, created_at) "
        "VALUES (?,?,?,?,?,?)",
        ("cred-home-token", "dev-kamino", "ingest_token", "home", _sha256("home-demo-token"), created_base),
    )
    conn.execute(
        "INSERT INTO device_credentials(id, device_id, kind, identifier, secret_hash, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (
            "cred-agent-token",
            "dev-macbook",
            "ingest_token",
            "macbook-agent",
            _sha256("agent-demo-token"),
            created_base,
        ),
    )

    settings_values = dict(SETTINGS)
    settings_values["vps_host"] = settings.vps_host
    settings_values["ssh_user"] = settings.ssh_user
    for key, value in settings_values.items():
        conn.execute(
            "INSERT INTO settings(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )

    for device_id, event_type, age, detail in EVENTS:
        conn.execute(
            "INSERT INTO events(device_id, event_type, at, detail) VALUES (?,?,?,?)",
            (device_id, event_type, seconds_ago(age), json.dumps({"seed": True, "note": detail})),
        )

    counts = {
        "devices": len(devices),
        "services": len(SERVICES),
        "forwards": len(FORWARDS),
        "listeners": len(LISTENERS),
        "collectors": len(collectors),
    }
    conn.execute(
        "INSERT INTO audit(at, actor, action, entity, before, after) VALUES (?,?,?,?,NULL,?)",
        (now, "system", "seed", "system", json.dumps(counts)),
    )
    return counts
