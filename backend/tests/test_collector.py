from datetime import datetime, timezone

from app.db import connect, prune
from app.probes import count_failed_units, normalize_tailscale, parse_temp_millic
from app.redact import redact_obj, redact_text
from app.series import downsample
from app.sshlog import parse_journal_line


def test_compressed_ipv6_is_fully_redacted():
    text = "seen 2001:db8:abcd::88fd:681b now"
    assert redact_text(text) == "seen [redacted] now"
    payload = redact_obj(
        {
            "ips": ["2001:db8::1", "192.0.2.9"],
            "source_ip": "203.0.113.8",
            "note": text,
        }
    )
    assert payload["ips"] == ["[redacted]", "[redacted]"]
    assert payload["source_ip"] == "[redacted]"
    assert "88fd" not in payload["note"]


def test_parse_temp_and_failed_units():
    assert parse_temp_millic("47400\n") == 47.4
    text = "0 loaded units listed.\n"
    assert count_failed_units(text) == 0
    assert count_failed_units("foo.service loaded failed failed boom\n") == 1


def test_ssh_parser_classifies_and_converts_timezone():
    accepted = parse_journal_line(
        "2026-12-19T14:31:01-06:00 host sshd[99]: Accepted publickey for operator "
        "from 203.0.113.10 port 51000 ssh2: ED25519"
    )
    assert accepted is not None
    assert accepted["event_type"] == "accepted_publickey"
    assert accepted["ts_utc"] == "2026-12-19T20:31:01Z"
    assert accepted["username"] == "operator"
    invalid = parse_journal_line(
        "2026-12-19T18:00:00Z host sshd[1]: Failed password for invalid user admin "
        "from 198.51.100.21 port 44002"
    )
    assert invalid is not None
    assert invalid["event_type"] == "invalid_user"
    failed = parse_journal_line(
        "2026-12-19T18:00:02Z host sshd[1]: Failed password for operator "
        "from 203.0.113.11 port 44003"
    )
    assert failed is not None
    assert failed["event_type"] == "failed_password"
    assert (
        parse_journal_line(
            "2026-12-19T18:00:05Z host sshd[1]: Disconnected from user operator 203.0.113.10 port 44004"
        )
        is None
    )


def test_tailscale_normalizer_drops_secrets():
    ip = ".".join(["192", "0", "2", "8"])
    payload = {
        "BackendState": "Running",
        "AuthURL": "https://example.invalid/auth",
        "Self": {
            "HostName": "pi5",
            "DNSName": "pi5.example.",
            "OS": "linux",
            "Online": True,
            "Relay": "",
            "TailscaleIPs": [ip],
            "PublicKey": "nodekey-should-not-leak",
        },
        "Peer": {
            "peer-1": {
                "HostName": "laptop",
                "DNSName": "laptop.example.",
                "OS": "linux",
                "Online": False,
                "Relay": "ord",
                "TailscaleIPs": [ip],
                "PublicKey": "peerkey-should-not-leak",
            }
        },
    }
    result = normalize_tailscale(payload)
    blob = str(result)
    assert "nodekey-should-not-leak" not in blob
    assert "peerkey-should-not-leak" not in blob
    assert "AuthURL" not in blob
    assert result["self"]["ips"] == [ip]
    assert result["peers"][0]["host_name"] == "laptop"


def test_downsample_keeps_small_series_and_caps_large_ones():
    small = [{"ts_utc": f"2026-01-01T00:{index:02d}:00Z", "cpu_temp_c": index} for index in range(10)]
    kept, reduced = downsample(small, max_points=480)
    assert reduced is False
    assert len(kept) == 10
    large = [{"ts_utc": f"2026-01-01T00:00:00Z", "cpu_temp_c": float(index)} for index in range(1000)]
    capped, reduced = downsample(large, max_points=480)
    assert reduced is True
    assert len(capped) <= 480
    assert capped[0]["cpu_temp_c"] is not None


def test_prune_drops_month_old_rows(data_dir):
    del data_dir
    from app.config import command_center_db

    conn = connect(command_center_db())
    conn.execute(
        """
        INSERT INTO telemetry_samples (
            ts_utc, cpu_temp_c, load_1m, load_5m, load_15m, ram_used_mb, ram_total_mb,
            disk_used_pct, disk_free_gb, failed_sys_units, failed_usr_units, gateway_active, anomaly_score
        ) VALUES ('2020-01-01T00:00:00Z', 1, 0, 0, 0, 1, 2, 3, 4, 0, 0, 1, 0)
        """
    )
    conn.execute(
        """
        INSERT INTO telemetry_samples (
            ts_utc, cpu_temp_c, load_1m, load_5m, load_15m, ram_used_mb, ram_total_mb,
            disk_used_pct, disk_free_gb, failed_sys_units, failed_usr_units, gateway_active, anomaly_score
        ) VALUES ('2026-12-19T00:00:00Z', 2, 0, 0, 0, 1, 2, 3, 4, 0, 0, 1, 0)
        """
    )
    conn.execute(
        """
        INSERT INTO ssh_events (
            event_hash, ts_utc, event_type, username, source_ip, source_port, raw_message
        ) VALUES ('old', '2020-01-01T00:00:00Z', 'invalid_user', 'x', '192.0.2.1', 1, 'old')
        """
    )
    prune(conn, days=30, now=datetime(2026, 12, 19, tzinfo=timezone.utc))
    conn.commit()
    temps = [row["cpu_temp_c"] for row in conn.execute("SELECT cpu_temp_c FROM telemetry_samples")]
    ssh_count = conn.execute("SELECT COUNT(*) AS n FROM ssh_events").fetchone()["n"]
    mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    sync = conn.execute("PRAGMA synchronous").fetchone()[0]
    conn.close()
    assert temps == [2]
    assert ssh_count == 0
    assert str(mode).lower() == "wal"
    assert sync == 1
