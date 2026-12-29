# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The trajectory viewer's `streamlit run` target.

Why it imports what it composes inside `main` is under "How these packages depend
on each other" behind `docs/architecture.md#observability`.
"""

from __future__ import annotations

if __package__:
    from orchestrator.apps.bootstrap import ensure_repo_root_on_path
else:
    from bootstrap import ensure_repo_root_on_path


ensure_repo_root_on_path(__file__)


def main() -> None:
    """Draw one run of the Streamlit trajectory viewer."""
    import streamlit as st

    from orchestrator.observability.analytics import settings as analytics_settings
    from orchestrator.observability.trajectory_viewer import (
        controls,
        page_render,
        page_setup,
    )

    page_setup.configure_page(st)
    page_setup.stop_if_unconfigured(st, analytics_settings)
    page = page_setup.load_trajectory_page(analytics_settings)
    filters = controls.render_trajectory_sidebar(st, page.options)
    page_render.render_trajectory_page(
        st,
        page,
        filters,
        controls.filter_page_runs(page, filters),
    )


if __name__ == "__main__":
    main()
