# Delta-Neutral Funding Bot

An acceptance-gated, Hyperliquid-first infrastructure pilot for delta-neutral
spot/perpetual funding capture.

The intended strategy is:

- hold long spot exposure;
- hold an equal coin-unit short perpetual;
- enter only when expected funding remains positive after fees, slippage, basis,
  peg and execution constraints;
- reconcile all state against the venue rather than trusting local order intent.

## Project status

**P1 acceptance in progress — testnet only.**

Current checkpoint: **v7.2.1 restart-integrity candidate**.

- 119 deterministic tests passing;
- integrated REST reconciliation and WebSocket monitoring;
- SQLite event, counter, snapshot and accounting persistence;
- independent risk supervision and kill-switch path;
- read-only 18-market readiness watcher;
- approval-bound alternative-market support;
- supervised testnet acceptance harness;
- restart-aware observation-integrity reporting;
- evidence export and always-on VPS deployment support.

The ordinary runtime remains observe-only. Strategy entries are disabled. The
acceptance harness can submit testnet orders only after fresh qualification,
preflight checks and an explicit confirmation phrase.

## Safety boundary

The exchange is authoritative. The process must be safe to restart at any
point, and order intent is never treated as proof of a fill or position.

Hard P1 constraints include:

- Hyperliquid testnet only;
- `P1_RUNTIME_MODE=observe`;
- `entries_enabled=false` in runtime health;
- account reconciliation before readiness;
- no resting orders before a supervised drill;
- two-sided spot and perpetual books;
- peg, spread, depth and taker-slippage caps;
- three consecutive fresh readiness passes;
- explicit approval for any alternative to the configured Tier-1 market;
- explicit confirmation phrases for every position-changing drill;
- final venue state must be `FLAT`.

Do not relax readiness thresholds merely to manufacture an acceptance pass.

## Architecture

The P1 runtime combines:

- authoritative REST account reconciliation;
- rotating WebSocket market-data sessions;
- strategy and market-data freshness checks;
- risk-state evaluation independent of strategy entry;
- persisted health, lifecycle and acceptance evidence;
- Telegram alerts and restricted `/status` and `/kill` commands;
- a read-only market watcher that never constructs or submits orders;
- supervised round-trip, loaded-kill and restart-while-hedged drills;
- real fill, fee, funding and P&L attribution collection;
- continuous-observation integrity based on completed cycles, cadence, boot IDs,
  host suspension, coverage and staleness.

## Local setup

Python 3.11 is recommended.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

pytest -q
ruff check src scripts tests
```

Expected at the v7.2.1 checkpoint:

```text
119 passed
All checks passed!
```

Create local configuration from the example:

```bash
cp .env.example .env
chmod 600 .env
```

Never commit `.env`, wallet keys, Telegram tokens, runtime databases or evidence
archives. Use only a Hyperliquid API/agent-wallet private key; never place the
master private key in this repository.

## Observe-only runtime

Build and start locally:

```bash
docker compose -f compose.p1.yaml build --no-cache p1-runtime
docker compose -f compose.p1.yaml up -d --force-recreate p1-runtime
```

Check runtime health:

```bash
docker compose -f compose.p1.yaml ps
docker compose -f compose.p1.yaml exec p1-runtime \
  python scripts/p1_healthcheck.py
```

A healthy runtime reports `READY`, `ws=True`, `reconcile=FLAT`, a fresh market
watcher and `entries_enabled=false`.

## Always-on deployment

The formal candidate must run on an always-on Linux host, not a laptop. Apply
the restart and log-rotation override:

```bash
docker compose \
  -f compose.p1.yaml \
  -f compose.p1.always-on.yaml \
  build --no-cache p1-runtime

docker compose \
  -f compose.p1.yaml \
  -f compose.p1.always-on.yaml \
  up -d p1-runtime
```

No inbound application port is required. Protect SSH with key authentication,
restrict `.env` to mode `600`, enable host security updates and retain the
`data/` volume across rebuilds.

## Market readiness

Inspect the latest state of every watched market:

```bash
docker compose -f compose.p1.yaml exec p1-runtime \
  python scripts/p1_market_readiness_status.py --limit 18
```

The watcher records a technical pass only when all configured market and
account requirements hold. Three consecutive passes emit one of:

```text
MARKET_PREFLIGHT_STREAK_COMPLETE ... supervised_drill_required=true ...
MARKET_TECHNICALLY_QUALIFIED ... mario_approval_required=true ...
```

Both alerts state `orders_sent=false entries=false`. An alert authorizes review,
not automatic trading.

Read-only qualification and preflight:

```bash
python scripts/p1_acceptance_harness.py qualification --notional 20
python scripts/p1_acceptance_harness.py preflight --notional 20
```

## Supervised P1 acceptance

Only after fresh qualification and direct supervision:

1. complete a $20 two-leg round trip;
2. verify genuine fills, fees, accounting and final `FLAT` state;
3. prove a loaded kill completes in under 60 seconds;
4. prove restart reconciliation while hedged without duplicate entry;
5. flatten and independently verify venue state;
6. generate a passing position-gate report;
7. freeze and rebuild the exact release-candidate commit;
8. complete an uninterrupted 168-hour observation window.

See [`docs/P1_ACCEPTANCE_HARNESS.md`](docs/P1_ACCEPTANCE_HARNESS.md) and the
versioned P1 runbooks under [`docs/`](docs/).

## Observation integrity

```bash
python scripts/p1_observation_status.py --required-hours 168
```

The report separates wall time from active observation and includes:

- completed and expected cycles;
- active coverage ratio;
- missed cycles and cadence overruns;
- largest gap and continuity breaks;
- watcher freshness;
- host suspensions;
- runtime boot changes;
- the current continuous-window start and duration.

Every boot-ID transition resets the formal continuous window. Container uptime
or first-to-last database timestamps alone cannot satisfy the soak gate.

## Acceptance report and evidence

```bash
python scripts/p1_acceptance_report.py
```

The formal P1 report requires all of these gates to pass:

- zero fatal or unhandled exceptions;
- no failed acceptance event;
- supervised round trip completed;
- real P&L attribution recorded;
- loaded kill under 60 seconds;
- restart while hedged verified;
- continuous 168-hour observation integrity.

Export a self-contained evidence archive after saving container logs:

```bash
docker compose -f compose.p1.yaml logs --no-color p1-runtime \
  > data/p1-runtime.log

python scripts/p1_evidence_export.py \
  --log data/p1-runtime.log \
  --required-hours 168
```

The exporter includes a consistent database backup, reports, logs, source
identity, manifest and hashes. It excludes `.env` and private keys.

## Repository layout

```text
src/funding_bot/   Runtime, venue, reconciliation, risk and accounting modules
scripts/           Operational, acceptance, reporting and evidence commands
tests/             Deterministic regression and safety coverage
docs/              Versioned P1 architecture and runbooks
compose.p1.yaml    Observe-only P1 runtime
compose.p1.always-on.yaml
                   Always-on restart and log-rotation override
data/              Ignored runtime state and evidence inputs
```

## Roadmap

- **P0:** research scaffold and deterministic strategy/risk foundations.
- **P1:** supervised testnet acceptance and seven-day release-candidate soak.
- **P2:** separately approved small live canary.
- **P3:** separately approved limited pilot.

No phase advances without its acceptance gates and explicit authorization.
