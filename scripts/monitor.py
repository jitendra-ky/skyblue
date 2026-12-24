"""Emit a bounded, credential-free health record for the Lightsail journal."""

import json
import os
import socket
import ssl
import time
from dataclasses import asdict, dataclass

import httpx
import psycopg
from sqlalchemy.engine import make_url


@dataclass(frozen=True, slots=True)
class Health:
    api_ms: int
    certificate_hours: int
    overdue_seconds: int
    failed_jobs: int

    @property
    def ok(self) -> bool:
        return self.certificate_hours >= 24 and self.overdue_seconds < 30 and self.failed_jobs == 0


def certificate_hours(address: str) -> int:
    context = ssl.create_default_context()
    with (
        socket.create_connection(("127.0.0.1", 443), timeout=5) as connection,
        context.wrap_socket(connection, server_hostname=address) as tls,
    ):
        certificate = tls.getpeercert()
        if not certificate:
            raise ValueError("certificate missing")
        return int((ssl.cert_time_to_seconds(str(certificate["notAfter"])) - time.time()) // 3600)


def check() -> Health:
    hours = certificate_hours(os.environ["PUBLIC_IP"])
    start = time.monotonic()
    response = httpx.get("http://127.0.0.1:8000/health", timeout=10, trust_env=False)
    response.raise_for_status()
    if response.json().get("status") != "ok":
        raise ValueError("health response")
    elapsed = round((time.monotonic() - start) * 1000)
    url = make_url(os.environ["DATABASE_URL"]).set(drivername="postgresql")
    with psycopg.connect(url.render_as_string(hide_password=False), connect_timeout=8) as conn:
        row = conn.execute("""SELECT
          GREATEST(0, floor(extract(epoch FROM now() - LEAST(
              (SELECT min(due_at) FROM jobs WHERE state='PENDING'),
              (SELECT min(lease_until) FROM jobs WHERE state='RUNNING')
          )))::int),
          (SELECT count(*) FROM jobs WHERE state='FAILED')""").fetchone()
        if row is None:
            raise RuntimeError("missing queue metrics")
        return Health(elapsed, hours, row[0], row[1])


def main() -> int:
    try:
        health = check()
        print(json.dumps(asdict(health) | {"ok": health.ok}))
        return int(not health.ok)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": type(exc).__name__}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
