#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Unit tests for Fixed Universal Window Geometry and DPI-aware Win32 Positioning (app.py).
Tests consistent sizing across all display resolutions, DPI scaling, centering, and boundary clamps.
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

# Add app directory to sys.path
APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import app


class TestWindowGeometry(unittest.TestCase):
    """Test fixed window geometry calculations across all display profiles."""

    def test_large_desktop_1080p(self):
        # 1920 x 1080
        tw, th, px, py = app.get_dynamic_window_geometry(1920, 1080)
        self.assertEqual(tw, 840)
        self.assertEqual(th, 590)
        self.assertEqual(px, (1920 - 840) // 2)
        self.assertEqual(py, (1080 - 590) // 2)

    def test_large_desktop_2k_and_4k(self):
        # 2560 x 1440 (2K)
        tw_2k, th_2k, px_2k, py_2k = app.get_dynamic_window_geometry(2560, 1440)
        self.assertEqual((tw_2k, th_2k), (840, 590))
        self.assertEqual(px_2k, (2560 - 840) // 2)
        self.assertEqual(py_2k, (1440 - 590) // 2)

        # 3840 x 2160 (4K)
        tw_4k, th_4k, px_4k, py_4k = app.get_dynamic_window_geometry(3840, 2160)
        self.assertEqual((tw_4k, th_4k), (840, 590))
        self.assertEqual(px_4k, (3840 - 840) // 2)
        self.assertEqual(py_4k, (2160 - 590) // 2)

    def test_laptop_displays_share_identical_fixed_size(self):
        for sw, sh in [(1366, 768), (1280, 720), (1440, 900)]:
            with self.subTest(screen=(sw, sh)):
                tw, th, px, py = app.get_fixed_window_geometry(sw, sh)
                self.assertEqual((tw, th), (840, 590))
                self.assertEqual(px, (sw - 840) // 2)
                self.assertEqual(py, (sh - 590) // 2)

    def test_minimum_dimension_clamping(self):
        # Ultra-low resolution (800 x 600) clamps safely without overflowing
        tw, th, px, py = app.get_dynamic_window_geometry(800, 600)
        self.assertEqual(tw, 776)
        self.assertEqual(th, 552)
        self.assertGreaterEqual(px, 0)
        self.assertGreaterEqual(py, 0)

    def test_boundary_and_invalid_inputs(self):
        # String inputs that can be converted
        tw, th, px, py = app.get_dynamic_window_geometry("1920", "1080")
        self.assertEqual((tw, th), (840, 590))

        # None inputs fallback safely without crashing
        tw_none, th_none, px_none, py_none = app.get_dynamic_window_geometry(None, None)
        self.assertIsInstance(tw_none, int)
        self.assertIsInstance(th_none, int)
        self.assertGreater(tw_none, 0)
        self.assertGreater(th_none, 0)

        # Invalid or non-positive inputs fallback to 1920x1080 logical -> 840x590
        tw_inv, th_inv, _, _ = app.get_dynamic_window_geometry("invalid", "invalid")
        self.assertEqual((tw_inv, th_inv), (840, 590))
        tw_neg, th_neg, _, _ = app.get_dynamic_window_geometry(-100, -100)
        self.assertEqual((tw_neg, th_neg), (840, 590))

    def test_dpi_aware_physical_scaling_in_find_and_adjust(self):
        from md2html.core.services.lifecycle_service import AppLifecycleState
        from md2html.adapters.os_win32 import window_manager

        state = AppLifecycleState()

        def fake_enum(cb, _lparam):
            cb(4242, 0)
            return 1

        with patch("ctypes.windll.user32.EnumWindows", side_effect=fake_enum), \
             patch("ctypes.windll.user32.IsWindowVisible", return_value=1), \
             patch("ctypes.windll.user32.GetWindowTextLengthW", return_value=16), \
             patch("ctypes.windll.user32.GetWindowTextW", side_effect=lambda h, buf, n: setattr(buf, "value", "Markdown to HTML")), \
             patch("ctypes.windll.user32.ShowWindow", return_value=1), \
             patch.object(window_manager, "_get_dpi_scale_for_hwnd", return_value=1.25), \
             patch.object(window_manager, "_get_monitor_work_area", return_value=(0, 0, 2400, 1300)), \
             patch("ctypes.windll.user32.SetWindowPos", return_value=1) as mock_set_pos:
            ok = window_manager.find_and_adjust_app_window(state, 840, 590, retries=1)
            self.assertTrue(ok)
            mock_set_pos.assert_called_once()
            args = mock_set_pos.call_args[0]
            # 840 * 1.25 = 1050, 590 * 1.25 = 738 (round(737.5))
            self.assertEqual(args[4], 1050)
            self.assertEqual(args[5], 738)

    def test_app_title_filter_excludes_editors(self):
        from md2html.adapters.os_win32.window_manager import _is_app_window_title

        self.assertTrue(_is_app_window_title("Markdown to HTML"))
        self.assertFalse(_is_app_window_title("app.py - Markdown to HTML - Visual Studio Code"))
        self.assertFalse(_is_app_window_title("Markdown to HTML - Sublime Text"))
        self.assertFalse(_is_app_window_title("Markdown to HTML - Antigravity"))

    def test_close_app_window_posts_wm_close(self):
        from md2html.core.services.lifecycle_service import AppLifecycleState
        from md2html.adapters.os_win32.window_manager import close_app_window

        state = AppLifecycleState()
        state.tracked_app_hwnds = {10101}

        with patch("ctypes.windll.user32.IsWindow", return_value=1) as mock_is_window, \
             patch("ctypes.windll.user32.PostMessageW", return_value=1) as mock_post:
            result = close_app_window(state)
            self.assertTrue(result)
            mock_is_window.assert_called_with(10101)
            mock_post.assert_called_once_with(10101, 0x0010, 0, 0)

    def test_close_app_window_stale_handle_falls_back_to_discovered(self):
        from md2html.core.services.lifecycle_service import AppLifecycleState
        from md2html.adapters.os_win32.window_manager import close_app_window

        state = AppLifecycleState()
        state.tracked_app_hwnds = {11111}  # stale dead handle

        with patch("ctypes.windll.user32.IsWindow", side_effect=lambda h: 1 if h == 22222 else 0), \
             patch("ctypes.windll.user32.PostMessageW", return_value=1) as mock_post:
            result = close_app_window(state, find_hwnds_fn=lambda: [22222])
            self.assertTrue(result)
            mock_post.assert_called_once_with(22222, 0x0010, 0, 0)

    def test_close_app_window_include_discovered_and_ensure_closed_fallback(self):
        from md2html.core.services.lifecycle_service import AppLifecycleState
        from md2html.adapters.os_win32.window_manager import close_app_window

        state = AppLifecycleState()
        state.tracked_app_hwnds = {1001}

        # Simulate 1001 closing immediately on WM_CLOSE, while 2002 stays alive (triggers SC_CLOSE)
        with patch("ctypes.windll.user32.IsWindow", return_value=1), \
             patch("ctypes.windll.user32.PostMessageW", return_value=1) as mock_post, \
             patch("md2html.adapters.os_win32.window_manager.time.sleep"):
            result = close_app_window(
                state,
                find_hwnds_fn=lambda: [1001, 2002],
                include_discovered=True,
                ensure_closed=True,
            )
            self.assertTrue(result)
            self.assertEqual(state.tracked_app_hwnds, set())
            sent = [c[0] for c in mock_post.call_args_list]
            self.assertIn((1001, 0x0010, 0, 0), sent)
            self.assertIn((2002, 0x0010, 0, 0), sent)
            # SC_CLOSE fallback (WM_SYSCOMMAND=0x0112, SC_CLOSE=0xF060)
            self.assertIn((1001, 0x0112, 0xF060, 0), sent)
            self.assertIn((2002, 0x0112, 0xF060, 0), sent)

    def test_apply_native_window_identity_safe_when_missing_or_zero(self):
        from md2html.adapters.os_win32.window_manager import _apply_native_window_identity

        self.assertFalse(_apply_native_window_identity(0))
        self.assertFalse(_apply_native_window_identity(12345, app_dir=Path("C:/nonexistent_md2html_dir")))

    def test_close_app_window_no_hwnds_returns_false(self):
        from md2html.core.services.lifecycle_service import AppLifecycleState
        from md2html.adapters.os_win32.window_manager import close_app_window

        state = AppLifecycleState()
        state.tracked_app_hwnds = set()
        result = close_app_window(state, find_hwnds_fn=lambda: [])
        self.assertFalse(result)

    def test_minimize_app_window_calls_sw_minimize(self):
        from md2html.core.services.lifecycle_service import AppLifecycleState
        from md2html.adapters.os_win32.window_manager import minimize_app_window

        # Case 1: tracked HWND
        state = AppLifecycleState()
        state.tracked_app_hwnds = {20202}
        with patch("ctypes.windll.user32.IsWindow", return_value=1), \
             patch("ctypes.windll.user32.ShowWindow", return_value=1) as mock_show:
            self.assertTrue(minimize_app_window(state))
            mock_show.assert_called_once_with(20202, 6)

        # Case 2: discovered HWND fallback when tracked set is empty
        state2 = AppLifecycleState()
        state2.tracked_app_hwnds = set()
        with patch("ctypes.windll.user32.IsWindow", return_value=1), \
             patch("ctypes.windll.user32.ShowWindow", return_value=1) as mock_show:
            self.assertTrue(minimize_app_window(state2, find_hwnds_fn=lambda: [30303]))
            self.assertIn(30303, state2.tracked_app_hwnds)
            mock_show.assert_called_once_with(30303, 6)

    def test_minimize_app_window_no_hwnds_returns_false(self):
        from md2html.core.services.lifecycle_service import AppLifecycleState
        from md2html.adapters.os_win32.window_manager import minimize_app_window

        state = AppLifecycleState()
        state.tracked_app_hwnds = set()
        result = minimize_app_window(state, find_hwnds_fn=lambda: [])
        self.assertFalse(result)


if __name__ == "__main__":
    unittest.main()
