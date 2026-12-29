# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The libpq URL the replay dials, as a log line shows it.

A libpq URL carries credentials in two distinct places -- the
`user:password@` netloc prefix and the `?user=&password=&sslpassword=&passfile=`
query string. Both forms collapse to `***` where the URL parses into them, while the scheme, host, database,
and every non-credential parameter survive so the operator can still tell which endpoint answered.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Compared without case: libpq refuses a `?PASSWORD=`, but only once the URL is
# logged, so that spelling has to redact like `?password=`.
_REDACTED_QUERY_PARAMS = frozenset(("user", "password", "passfile", "sslpassword"))


def redacted_netloc(parts: Any) -> str:
    if not parts.username and not parts.password:
        return parts.netloc
    host = parts.hostname or ""
    netloc = f"{host}:{parts.port}" if parts.port else host
    return f"***@{netloc}" if netloc else "***"


def redacted_query(query: str) -> str:
    if not query:
        return query
    pairs = parse_qsl(query, keep_blank_values=True)
    redacted_pairs = [
        (key, "***" if key.lower() in _REDACTED_QUERY_PARAMS else param_value) for key, param_value in pairs
    ]
    if redacted_pairs == pairs:
        return query
    return urlencode(redacted_pairs, safe="*")


def redact_db_url(url: str) -> str:
    """Strip credentials from a libpq URL before it lands in a log line.

    A keyword/value DSN, and a URL whose user or password holds a raw `#`, `?`, or `/`, can leave a password in the
    line, even where a credential parsed out of the query is redacted beside it. Where the netloc
    holds a user or password, a port that does not parse raises `ValueError`, such as one followed by another host.
    """
    if not url:
        return url
    try:
        parts = urlsplit(url)
    except ValueError:
        return "<db-url-unparseable>"
    return urlunsplit(
        (
            parts.scheme,
            redacted_netloc(parts),
            parts.path,
            redacted_query(parts.query),
            parts.fragment,
        )
    )
