# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The inline SVG a KPI tile's sparkline reaches the browser as.

A sparkline is written as markup rather than asked of Plotly: it is one
polyline and one filled path in a box a KPI tile has room for, so a page that
drew its three as figures would pay for three charts to render a shape with no
axis, legend, or hover in it.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from orchestrator.observability.dashboard.sparkline_points import (
    sparkline_points,
)

DEFAULT_SPARKLINE_WIDTH = 96
DEFAULT_SPARKLINE_HEIGHT = 26


@dataclass(frozen=True)
class SparklinePaths:
    """The two strings one projected window is written as."""

    polyline: str
    area: str


@dataclass(frozen=True)
class SparklineRequest:
    """One line as the caller asked for it: its days, hue, and box."""

    samples: Sequence[float]
    color: str
    width: int
    height: int


def sparkline_paths(
    points: Sequence[tuple[float, float]],
    *,
    height: int,
) -> SparklinePaths:
    """Write one projection as both the stroked line and the tint under it, so the tint cannot shade another line."""
    # The inset the points were laid out inside, so the fill closes on the line
    # the window's lowest day is drawn on.
    padding = 2
    polyline = " ".join(map(sparkline_point_text, points))
    area = sparkline_area_path(points, height=height, padding=padding)
    return SparklinePaths(polyline=polyline, area=area)


def sparkline_point_text(point: tuple[float, float]) -> str:
    """One projected day, rounded to the precision the markup carries."""
    return f"{point[0]:.1f},{point[1]:.1f}"


def sparkline_area_path(
    points: Sequence[tuple[float, float]],
    *,
    height: int,
    padding: int,
) -> str:
    """Trace the line, then close it along the baseline into a fill."""
    baseline = height - padding
    first_x = points[0][0]
    last_x = points[-1][0]
    segments = " L".join(map(sparkline_point_text, points))
    return (
        f"M{first_x:.1f},{baseline:.1f}"
        f" L{segments}"
        f" L{last_x:.1f},{baseline:.1f} Z"
    )


def render_sparkline(request: SparklineRequest) -> str:
    """Draw one window, or hold the tile's room with an empty box."""
    points = sparkline_points(
        request.samples,
        width=request.width,
        height=request.height,
    )
    if not points:
        return (
            f'<svg width="{request.width}" height="{request.height}" '
            f'viewBox="0 0 {request.width} {request.height}"></svg>'
        )
    paths = sparkline_paths(points, height=request.height)
    return (
        f'<svg width="{request.width}" height="{request.height}" '
        f'viewBox="0 0 {request.width} {request.height}" style="display:block">'
        f'<path d="{paths.area}" fill="{request.color}" fill-opacity="0.18" />'
        f'<polyline points="{paths.polyline}" fill="none" stroke="{request.color}" '
        'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" />'
        "</svg>"
    )


def sparkline_svg(
    samples: Sequence[float],
    *,
    color: str,
    width: int = DEFAULT_SPARKLINE_WIDTH,
    height: int = DEFAULT_SPARKLINE_HEIGHT,
) -> str:
    """Render one window as an inline SVG in a box of the tile's size unless the caller names another."""
    return render_sparkline(
        SparklineRequest(samples=samples, color=color, width=width, height=height),
    )
