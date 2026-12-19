from app.alerts import alert_reasons, alert_status


def _sample(**overrides):
    base = {
        "disk_used_pct": 40,
        "cpu_temp_c": 50,
        "failed_sys_units": 0,
        "failed_usr_units": 0,
        "gateway_active": 1,
    }
    base.update(overrides)
    return base


def test_disk_threshold_is_inclusive():
    assert "disk" not in alert_reasons(_sample(disk_used_pct=79.99))
    assert "disk" in alert_reasons(_sample(disk_used_pct=80))
    assert "disk" in alert_reasons(_sample(disk_used_pct=80.1))


def test_temp_threshold_is_inclusive():
    assert "temp" not in alert_reasons(_sample(cpu_temp_c=74.99))
    assert "temp" in alert_reasons(_sample(cpu_temp_c=75))
    assert "temp" in alert_reasons(_sample(cpu_temp_c=75.1))


def test_failed_units_and_gateway():
    assert "failed_units" in alert_reasons(_sample(failed_sys_units=1))
    assert "failed_units" in alert_reasons(_sample(failed_usr_units=2))
    assert "failed_units" not in alert_reasons(_sample())
    assert "gateway" in alert_reasons(_sample(gateway_active=0))
    assert "gateway" not in alert_reasons(_sample(gateway_active=1))


def test_status_labels():
    assert alert_status(None)["status"] == "UNKNOWN"
    assert alert_status(_sample())["status"] == "OK"
    assert alert_status(_sample(cpu_temp_c=75, disk_used_pct=80))["status"] == "ALERT"
