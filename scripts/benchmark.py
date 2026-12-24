"""Start real local HTTP and worker processes against an empty validation database."""

import argparse
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

import httpx
import psycopg
from sqlalchemy.engine import make_url

from scripts.scenarios import Scenario


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "scenario",
        choices=list(Scenario),
        type=Scenario,
    )
    parser.add_argument("--port", type=int, default=8310)
    parser.add_argument("--apis", type=int, default=3)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--riders", type=int, default=100)
    parser.add_argument("--duration", type=int)
    parser.add_argument("--output", type=Path, default=Path(".local/report.json"))
    args = parser.parse_args()
    if min(args.workers, args.apis, args.riders) < 1 or (
        args.duration is not None and args.duration < 1
    ):
        parser.error("Counts and duration must be positive")
    if args.scenario in (Scenario.BURST, Scenario.STREAMS) and args.riders != 100:
        parser.error("Burst and streams require 100 riders")
    url = make_url(os.environ["DATABASE_URL"])
    if url.host not in {"localhost", "127.0.0.1"} or not (url.database or "").endswith("_test"):
        raise ValueError("Use an empty local *_test database")
    with psycopg.connect(
        url.set(drivername="postgresql").render_as_string(hide_password=False)
    ) as conn:
        found = conn.execute("select to_regclass('public.orders')").fetchone()
        if not found or found[0] is not None:
            raise ValueError("Validation requires a fresh empty database")
    env = os.environ | dict(
        JWT_SECRET=secrets.token_hex(40),
        WEBHOOK_SECRET=secrets.token_hex(32),
        ENVIRONMENT="benchmark",
        POOL_SIZE="5",
        WORKER_POOL_SIZE="8",
        EVAL_ENABLED="true",
        ENABLE_MODEL="false",
        PYTHONUNBUFFERED="1",
    )
    args.output.parent.mkdir(exist_ok=True, parents=True)
    base = f"http://127.0.0.1:{args.port}"
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env, check=True)
    children: list[subprocess.Popen[bytes]] = []
    with args.output.with_suffix(".log").open("w") as log:
        try:
            for command in [
                ["scripts.serve", "--port", str(args.port + i)] for i in range(args.apis)
            ] + [["tomato.worker"]] * args.workers:
                children.append(
                    subprocess.Popen(
                        [sys.executable, "-m", *command],
                        env=env,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                )
            with httpx.Client(trust_env=False) as client:
                for _ in range(120):
                    if any(p.poll() is not None for p in children):
                        raise RuntimeError("API or worker stopped during startup")
                    try:
                        if all(
                            client.get(f"http://127.0.0.1:{args.port + i}/health").status_code
                            == 200
                            for i in range(args.apis)
                        ):
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(0.25)
                else:
                    raise TimeoutError("startup")
            extra = ["--duration", str(args.duration)] if args.duration else []
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "scripts.simulator",
                    args.scenario,
                    "--base",
                    base,
                    "--apis",
                    str(args.apis),
                    "--riders",
                    str(args.riders),
                    "--output",
                    str(args.output),
                    "--pids",
                    ",".join(str(p.pid) for p in children),
                    *extra,
                ],
                env=env,
                check=True,
            )
        finally:
            for p in children:
                if p.poll() is None:
                    p.terminate()
                p.wait(timeout=15)


if __name__ == "__main__":
    main()
