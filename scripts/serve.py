"""Selector-based entry point for Psycopg on native Windows."""

import argparse

import uvicorn

from tomato.adapters.postgres.database import run

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    run(
        uvicorn.Server(
            uvicorn.Config("tomato.api:app", host="127.0.0.1", port=args.port, access_log=False)
        ).serve()
    )
