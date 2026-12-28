# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Application entrypoints: the ``streamlit run`` targets an operator starts
the two Streamlit pages with, and the repo-root ``sys.path`` shim a script
launch of them goes through, as opposed to the domain owners those targets
compose. An app names owners and no owner names an app. Callers name the app
they start, so this initializer binds nothing.
"""
