# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The analytics page's `streamlit run` target.

Why each function below imports what it uses is under "How these packages depend
on each other" behind `docs/architecture.md#observability`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if __package__:
    from orchestrator.apps.bootstrap import ensure_repo_root_on_path
else:
    from bootstrap import ensure_repo_root_on_path


ensure_repo_root_on_path(__file__)

if TYPE_CHECKING:
    from orchestrator.observability.dashboard.page_models import (
        DashboardModules,
    )


def main() -> None:
    """Draw one run of the Streamlit analytics page."""
    import streamlit as st

    run_dashboard(st)


def load_dashboard_modules(st: Any) -> DashboardModules:
    """Bind the three handles every pass below is handed together."""
    import pandas as pd

    from orchestrator.observability.dashboard import theme
    from orchestrator.observability.dashboard.page_models import (
        DashboardModules,
    )

    return DashboardModules(st=st, pd=pd, theme=theme)


def configure_dashboard(modules: DashboardModules) -> None:
    """Settle the page's own chrome before a reading is drawn onto it."""
    modules.st.set_page_config(
        page_title="Orchestrator Analytics",
        layout="wide",
    )
    modules.st.markdown(modules.theme.PAGE_CSS, unsafe_allow_html=True)


def stop_if_dashboard_unconfigured(modules: DashboardModules) -> None:
    """Warn and stop the script when the analytics settings load without a database URL."""
    from orchestrator.observability.dashboard import read_mode

    message = read_mode.db_unconfigured_message()
    if not message:
        return
    modules.st.warning(message)
    modules.st.stop()


def run_dashboard(st: Any) -> None:
    """Open the page on the two reads no filter narrows, and draw it."""
    from orchestrator.observability.dashboard import static_metadata

    modules = load_dashboard_modules(st)
    configure_dashboard(modules)
    stop_if_dashboard_unconfigured(modules)
    render_dashboard(
        modules,
        *static_metadata.read_static_metadata(st=modules.st),
    )


def render_dashboard(
    modules: DashboardModules,
    extent: Any,
    options: Any,
) -> None:
    """Draw the window those two reads allow, or the state that there is none."""
    from orchestrator.observability.dashboard import (
        page_controls,
        page_pipeline,
        page_sections,
        page_states,
    )

    if extent.min_ts is None or extent.max_ts is None:
        page_states.render_no_data(
            st=modules.st,
            extent=extent,
            theme=modules.theme,
        )
        return
    page = page_controls.prepare_dashboard_page(modules, extent, options)
    loaded = page_pipeline.load_dashboard_data(modules, page)
    # A window the first wave answered with no event ends the load there, so
    # there is nothing for the panels beneath to be drawn from.
    if loaded is None:
        return
    page_sections.render_dashboard_widgets(modules, page, loaded)


if __name__ == "__main__":
    main()
