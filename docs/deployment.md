# Lightsail and Neon deployment

[Interactive API](https://3.132.22.75/docs) · [OpenAPI](https://3.132.22.75/openapi.json) · [Health](https://3.132.22.75/health) · [Evaluation walkthrough](../README.md#evaluation-walkthrough)

This is a **public evaluator for synthetic data only**. Anyone can provision evaluation actors and sign test payments with the published test key. Do not send real payments, personal data or actual rider locations. Requests can consume database and model quota.

## Live configuration

| Component | Configuration |
| --- | --- |
| AWS Lightsail | `tomato-live-eval`, Ohio `us-east-2a`, Ubuntu 24.04, `small_3_0`, 2 vCPUs, 2 GB RAM |
| Network | Static IPv4 `tomato-live-eval-ip` at `3.132.22.75`. TCP 80 and 443 public. SSH restricted to the operator’s /32. No public database listener on the host. |
| Nginx | HTTP 308 except ACME challenges. TLS on 443. Unexpected hosts receive 421. No proxy buffering or caching, so SSE reaches the client as events occur. |
| Services | One Uvicorn process on `127.0.0.1:8000` and one separate queue worker. Each runs as its own unprivileged systemd user with automatic restart. |
| Database | Neon in Ohio, PostgreSQL 18, PostGIS 3.6, Alembic `0003`. Bounded runtime pools use verified TLS and the pooled endpoint. Migrations use the direct endpoint. |
| Support | LangChain and Amazon Nova Lite in `us-east-1`. The API falls back to verified order facts if model calls fail. |

The [Linux IPv4 bundle](https://aws.amazon.com/lightsail/pricing/) costs **$12 per month** before tax and overages. Neon and Bedrock usage are separate. Worker polling and minute-by-minute health checks keep [Neon compute active](https://neon.com/docs/introduction/scale-to-zero). Monitor compute hours, transfer and token usage against the account limits.

## Verify the public service

Run from the project root with uv and Python 3.12. This creates a synthetic customer, restaurant, rider and order on the live evaluator. The records remain in Neon for audit. The command does not use the database owner credential.

```sh
uv run --locked python -m scripts.verify_deployment https://3.132.22.75
```

The [verifier](../scripts/verify_deployment.py) checks trusted HTTPS, health, Swagger, the ten-route contract and rejection of an unauthenticated read. It creates actors, replays a checkout, signs the mock payment, accepts the order, pings the rider and marks the kitchen ready. It polls for an offer, accepts it, checks pickup and support, then confirms delivery, cleared live fields, end of stream and a terminal reconnect. It prints only a summary. Run pytest and simulator workloads against isolated test databases. **Never point pytest at this evaluator**.

After rolling out M14a with its default settings, append `--check-rate-limit` to the verifier command. It waits for the pickup question to refill, then sends six support requests together for the delivered order. Expect five successes, one `429 RATE_LIMITED`, a successful order read and one successful retry after `Retry-After`. This opt-in probe makes seven additional HTTP support requests. Admitted requests can incur model charges.

## Provision or rebuild

1. Use a dedicated Ubuntu 24.04 Lightsail instance in Ohio with an attached static IPv4 address. Open TCP 80 for ACME and redirects and TCP 443 for HTTPS. Restrict TCP 22 to the administrator's current public IP. Verify the SSH host key through a trusted channel before transferring any configuration. After an operator IP change, update the /32 rule from the Lightsail control plane.
2. Install Nginx, CA certificates, curl, Python 3.12 and snapd. Enable Nginx. Install Certbot with `sudo snap install --classic certbot`. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) on the host for the deployment user. The first deployment used uv 0.12.1 and Certbot 5.12.1.
3. From a trusted workstation with the Neon owner connection in a private environment, run `uv run --locked alembic upgrade head` once and confirm `uv run --locked alembic current`. [Alembic](../migrations/env.py) removes the Neon pooler suffix. Check the schema and backup or restore point before changing a database that contains data.
4. On a new database, create the PostgreSQL login `tomato_live_eval` without administrator privileges. Set a high-entropy password through a secure prompt such as psql's `\password tomato_live_eval`. Apply [grants.sql](../deploy/lightsail/grants.sql) as owner after migration. Confirm that the runtime login can access only the required objects and cannot create schema objects or delete orders. Review grants with each migration.
5. Create `/opt/tomato/releases` and root-owned `/etc/tomato` with mode 0700 on the latter. Transfer the two environment files over verified SSH directly into root-owned files with mode 0600. Use one assignment per line. Keep database owner credentials, AWS CLI profiles, private keys and local dotenv files out of the release archive.

| File | Settings |
| --- | --- |
| `/etc/tomato/runtime.env` | `ENVIRONMENT=lightsail-eval`, `PUBLIC_IP=3.132.22.75`, `POOL_SIZE=10`, `WORKER_POOL_SIZE=12`, `DATABASE_URL` for the restricted login |
| `/etc/tomato/api.env` | `EVAL_ENABLED=true`, a fresh random `JWT_SECRET` of at least 32 bytes, `WEBHOOK_SECRET` from the [mock contract](problem_statement.md#3-payment-webhook), `ENABLE_MODEL=true`, `AWS_REGION=us-east-1`, `AWS_BEARER_TOKEN_BEDROCK` and optionally `SUPPORT_MODEL` |

Use a URL-encoded login and password in the pooled PostgreSQL URL. On this host the connection string ends with `?sslmode=verify-full&channel_binding=require&sslrootcert=/etc/ssl/certs/ca-certificates.crt`. The explicit Ubuntu trust store is important for the bundled libpq. The service users have `/nonexistent` as their home, which avoids libpq probing a directory blocked by `ProtectHome`.

## Release an update

**M14a upgrade from M13** — Before deploying the API, apply migration `0003` using the owner connection and reapply [grants.sql](../deploy/lightsail/grants.sql) to the existing evaluator role. The API needs `SELECT`, `INSERT` and `UPDATE` on `rate_limit_buckets`.

The API defaults to `SUPPORT_RATE_LIMIT_ENABLED=true`, `SUPPORT_RATE_LIMIT_BURST=5` and `SUPPORT_RATE_LIMIT_REFILL_SECONDS=10`. Keep values consistent across instances. To bypass the limit, set `SUPPORT_RATE_LIMIT_ENABLED=false` in `api.env` and restart the API. Existing buckets continue to refill with time. A rollback to the M13 application can leave the new table in place.

From a clean, tested commit, build only the tracked runtime files. The following Bash example assumes a verified SSH config alias `tomato-eval` for the Ubuntu user. Use the actual host address in the TLS step if rebuilding elsewhere.

```sh
set -eu
git archive --format=tar.gz --output=tomato-release.tar.gz HEAD -- \
  tomato pyproject.toml uv.lock scripts/__init__.py scripts/monitor.py deploy/lightsail
sha256sum tomato-release.tar.gz > tomato-release.sha256
scp tomato-release.tar.gz tomato-release.sha256 tomato-eval:
ssh tomato-eval
```

On the host, verify the hash matches the workstation. Record the previous target of `/opt/tomato/current` for rollback. Use a new release directory for every changed archive.

```sh
set -eu
sha256sum -c tomato-release.sha256
release=/opt/tomato/releases/$(cut -c1-12 tomato-release.sha256)
test ! -e "$release"
sudo install -d -o ubuntu -g ubuntu -m 755 "$release"
tar -xzf tomato-release.tar.gz -C "$release"
cd "$release"
sudo bash deploy/lightsail/https.sh 3.132.22.75
bash deploy/lightsail/activate.sh
```

[HTTPS setup](../deploy/lightsail/https.sh) disables the stock welcome site on this dedicated server, requests a short-lived IP certificate when absent, validates Nginx and installs a renewal hook. Keep port 80 open for validation. [Activation](../deploy/lightsail/activate.sh) syncs the lockfile without dev dependencies, makes the release root-owned, installs the systemd units, switches the current symlink, restarts services and runs readiness and monitoring checks. The restart can briefly interrupt traffic. Rerun the public verifier after activation.

## Operate and recover

```sh
systemctl is-active nginx tomato-api tomato-worker tomato-monitor.timer snap.certbot.renew.timer
sudo systemctl start tomato-monitor.service
sudo journalctl -u tomato-monitor -n 12 --no-pager
sudo journalctl -u tomato-api -u tomato-worker --since "10 minutes ago" --no-pager
sudo /snap/bin/certbot renew --dry-run --run-deploy-hooks
```

Every minute the [monitor](../scripts/monitor.py) checks service state, the certificate on loopback for the public IP, application health including PostGIS and queue state. It exits unsuccessfully for fewer than 24 hours of certificate validity, a pending job or expired lease at least 30 seconds overdue, any failed job, or an unavailable dependency. Inspect the journal for failures. No external paging service is configured. The monitor runs on the same host, so check the public URL independently after any outage.

- **Rollback.** If the previous release supports the current schema, restore its service files and proxy config, run `sudo systemctl daemon-reload`, point `/opt/tomato/current` back with `sudo ln -sfnT /opt/tomato/releases/PREVIOUS /opt/tomato/current`, restart the API, worker and monitor timer, then repeat the checks. Stop and plan database recovery separately if the schema is incompatible.
- **Secrets.** Rotate credentials shared during setup. Update the appropriate root-only files and restart affected services. JWT rotation invalidates existing sessions. Rotate the separate owner connection on the operator workstation. Disable evaluation and replace the public mock secret before any private use.
- **Retirement.** Preserve required records and backups. After approval, remove the instance, release the static IP and revoke the dedicated credentials. [Lightsail charges for stopped instances](https://aws.amazon.com/lightsail/faq/). The Neon project has an independent lifecycle.

## Verification record

### M14a support rate limiting

On 25 December 2026 UTC, [GitHub Actions](https://github.com/jitendra-ky/skyblue/actions/runs/51780370905) built and exercised Docker Compose for [`c9d9536`](https://github.com/jitendra-ky/skyblue/commit/c9d95364d86e90a4aa7685fb55c0acd9b3883225). All 58 tests passed in 17.21 s. Ruff and mypy passed.

The migration and grants passed on a temporary Neon branch and then on the evaluator. All 302 existing deliveries remained intact. The runtime role can select, insert and update buckets. It has no delete permission on the table or create permission on the schema. The new release is `/opt/tomato/releases/579358ab429a`. The archive checksum and all 87 tracked file contents matched before activation.

| Public check | Observed result |
| --- | --- |
| Delivery | The HTTPS verifier exercised all ten routes with synthetic order 303. The first offer appeared after 1.14 s. The order reached DELIVERED, the stream closed and the reconnect returned the terminal snapshot. Neon confirmed payment, assignment closure and zero rider load. |
| Support | Five concurrent questions succeeded. The sixth received `429 RATE_LIMITED` with `Retry-After: 10`. The order remained readable and the retry succeeded after ten seconds. Neon recorded seven distinct support requests including the pickup question and the retry. This check does not measure live model performance. |
| Operations | Nginx, the API, worker and both timers were active. The monitor reported 123 ms for its API check, 140 hours of certificate validity, zero overdue seconds and zero failed jobs. |

### M13 initial deployment

On 24 December 2026 UTC the first startup exposed a protected-home lookup and a CA bundle mismatch. Setting the service home and explicit trusted CA path restored verified TLS. The first live order passed after that correction. The final archive was installed at `/opt/tomato/releases/13c45ea6cce4` after SHA-256 verification.

| Check | Observed result |
| --- | --- |
| Public lifecycle | Orders 1 and 2 both reached DELIVERED across all ten routes. Readiness request to observed offer took 1.203 s and 1.172 s from the external client. Both SSE streams closed correctly and reconnected to a terminal snapshot. |
| Neon readback | Both payments APPLIED. Both assignments ended, both rider loads returned to zero and each order had three support tool audit entries. The grants script also passed a rolled-back validation against Neon. |
| Network | HTTP 308, unexpected host 421, Swagger 200, missing authorization 401. Ten warm external HTTPS health requests took 287.2–291.7 ms with median 288.25 ms. These include network latency. |
| Operations | Nginx and systemd configuration checks passed. API, worker, monitor timer and certificate timer enabled and active. Renewal simulation and Nginx reload succeeded. Sampled queue checks showed zero overdue seconds and zero failed jobs. |
| Support | The endpoint answered from verified order data. A separate live model probe returned `ThrottlingException`. Model performance remains unverified. |
| Local regression | 53 tests passed in 81.11 s. Lockfile, Ruff, formatting for 136 files and mypy for 116 source files passed. |

The [100-rider, 300-order comparison](lightsail_burst.md) covers both this release and the [M12 validation stack](validation.md). The deployment passed both capacity checkpoints. The first 100 simultaneous GPS pings exceeded their p95 budget. Monthly uptime, external alerts and disaster recovery remain unverified.
