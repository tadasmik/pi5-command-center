"""Allowlisted perm-audit command. Read-only; no shell."""

from __future__ import annotations

from app.perms import check_permissions, format_permission_report


def main() -> int:
    rows = check_permissions()
    print(format_permission_report(rows), end="")
    return 0 if all(row["status"] == "ok" for row in rows) else 2


if __name__ == "__main__":
    raise SystemExit(main())
