#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Backward-compatible entrypoint and module alias for markdown_to_html_app.py."""

import sys

import markdown_to_html_app as _impl

if __name__ == "__main__":
    sys.modules["app"] = _impl
    sys.modules["markdown_to_html_app"] = _impl
    _impl.run_entrypoint()
else:
    sys.modules[__name__] = _impl
