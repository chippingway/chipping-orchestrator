# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The connection one replay runs on, and the rollup refresh it tries behind its commit.

psycopg is named inside the two factories rather than at module scope, so the
load path stays driver-free and a missing driver only surfaces on a sync that
actually dials.
"""
from __future__ import annotations

import logging
import time
from typing import Any

DAILY_ROLLUP_VIEW = "analytics_daily_rollup"

log = logging.getLogger("orchestrator.analytics.sync")


def default_connect(db_url: str) -> Any:
    """Open the driver connection, importing psycopg at call time."""
    try:
        import psycopg
    except ImportError as error:
        raise RuntimeError(
            "psycopg is required for analytics_sync; reinstall chipping-orchestrator "
            "or run `env -u VIRTUAL_ENV -u CONDA_PREFIX poetry sync` in a source checkout"
        ) from error
    return psycopg.connect(db_url)


def default_json_adapter(payload: Any) -> Any:
    """Wrap a JSONB cell in psycopg's `Json`, since psycopg 3 adapts no bare dict.

    Without the driver installed the cell passes through as it is, for a
    caller's own connection.
    """
    try:
        from psycopg.types.json import Json
    except ImportError:
        return payload
    return Json(payload)


def rollback_quietly(conn: Any, message: str) -> None:
    """Roll `conn` back, downgrading a rollback failure to a logged no-op.

    The rollback failure is swallowed rather than masking the original error
    that triggered the rollback.
    """
    try:
        conn.rollback()
    except Exception:
        log.exception(message)


def close_quietly(conn: Any) -> None:
    """Close `conn`, downgrading a close failure to a logged no-op.

    A driver whose `close` raises must neither turn a committed sync into a
    failure nor replace the error a failed one is already raising.
    """
    try:
        conn.close()
    except Exception:
        log.exception("analytics_sync: connection close failed")


def execute_rollup_refresh(conn: Any) -> None:
    """Run the non-concurrent rollup refresh and log its timing."""
    sql = f"REFRESH MATERIALIZED VIEW {DAILY_ROLLUP_VIEW}"
    refresh_start = time.monotonic()
    log.info(
        "analytics_sync: refreshing materialized view %s",
        DAILY_ROLLUP_VIEW,
    )
    with conn.cursor() as cur:
        cur.execute(sql)
    conn.commit()
    log.info(
        "analytics_sync: refreshed %s in %.3fs",
        DAILY_ROLLUP_VIEW,
        time.monotonic() - refresh_start,
    )


def refresh_daily_rollup(conn: Any) -> None:
    """Refresh the daily rollup materialized view after a successful sync.

    Issues a non-concurrent `REFRESH MATERIALIZED VIEW` over the view
    defined in `analytics-db/init/01-schema.sql`. Non-concurrent is
    the safe default because it does not require the view to be
    populated and blocks no write to the events table; it does take an
    `ACCESS EXCLUSIVE` lock on the view itself for the duration of
    the rebuild, which is fine for the operator-driven sync (the
    dashboard tolerates a brief blocked read).

    Exceptions are logged and swallowed: the inserts are already durable, so
    a refresh failure never aborts the sync.
    """
    try:
        execute_rollup_refresh(conn)
    except Exception:
        log.exception(
            "analytics_sync: refresh of %s failed; sync still committed",
            DAILY_ROLLUP_VIEW,
        )
        rollback_quietly(conn, "analytics_sync: rollback after refresh failure failed")
