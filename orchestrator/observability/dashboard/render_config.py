# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The Plotly configuration every figure on the page is handed.

The page is read rather than driven, so the hover toolbar is off.

The mapping is a read-only proxy rather than a plain dict because it is shared by every
call site. A caller hands Plotly a copy -- the proxy is not JSON-serializable
-- and copying is what keeps one panel's config from becoming the next panel's.
"""
from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

PLOTLY_CONFIG: Mapping[str, Any] = MappingProxyType({"displayModeBar": False})
