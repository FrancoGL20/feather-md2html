#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Unit tests for global Win32 hotkeys, Windows autostart (winreg),
.lnk shortcut hotkey sync, and AppLifecycleState pending UI action queue.
All OS-mutating operations (winreg, PowerShell .lnk, user32 hotkeys) are mocked
or isolated so the host environment is never modified.
"""

import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from md2html.adapters.os_win32 import autostart, hotkeys, shortcut_hotkey
from md2html.core.services.lifecycle_service import AppLifecycleState
from tests.test_helpers import safe_temp_dir


class TestHotkeyParsingAndValidation(unittest.TestCase):
    """Tests for parse_hotkey, validate_hotkey, and normalize_hotkey."""

    def test_parse_valid_combos_and_aliases(self):
        parsed = hotkeys.parse_hotkey("control+alt+m")
        self.assertIsNotNone(parsed)
        mods, vk, canonical = parsed
        self.assertEqual(mods, hotkeys.MOD_CONTROL | hotkeys.MOD_ALT)
        self.assertEqual(vk, ord("M"))
        self.assertEqual(canonical, "Ctrl+Alt+M")

        parsed2 = hotkeys.parse_hotkey("Shift + Ctrl + alt + m")
        self.assertEqual(parsed2[2], "Ctrl+Alt+Shift+M")
        self.assertEqual(
            parsed2[0],
            hotkeys.MOD_CONTROL | hotkeys.MOD_ALT | hotkeys.MOD_SHIFT,
        )

        parsed3 = hotkeys.parse_hotkey("meta+alt+f9")
        self.assertEqual(parsed3[2], "Alt+Win+F9")
        self.assertEqual(parsed3[1], 0x78)

        parsed4 = hotkeys.parse_hotkey("Ctrl+Alt+ArrowUp")
        self.assertEqual(parsed4[2], "Ctrl+Alt+Up")

    def test_parse_invalid_combos(self):
        for bad in ("", "   ", "M", "Ctrl", "Ctrl+Alt", "Ctrl+Alt+M+N", "Ctrl+Alt+UnknownKey", None, 123):
            self.assertIsNone(hotkeys.parse_hotkey(bad), f"Debió rechazar {bad!r}")

    def test_validate_hotkey_accepts_safe_combos_and_empty(self):
        ok, err, canonical = hotkeys.validate_hotkey("")
        self.assertTrue(ok)
        self.assertIsNone(err)
        self.assertEqual(canonical, "")

        for valid, expected in [
            ("Ctrl+Alt+M", "Ctrl+Alt+M"),
            ("Ctrl+Alt+Shift+M", "Ctrl+Alt+Shift+M"),
            ("Alt+F9", "Alt+F9"),
            ("Ctrl+F10", "Ctrl+F10"),
            ("Win+Alt+Space", "Alt+Win+Space"),
            ("Ctrl+Shift+V", "Ctrl+Shift+V"),
        ]:
            ok, err, canon = hotkeys.validate_hotkey(valid)
            self.assertTrue(ok, f"Debió aceptar {valid}: {err}")
            self.assertIsNone(err)
            self.assertEqual(canon, expected)

    def test_validate_hotkey_rejects_unsafe_combos(self):
        for unsafe in ("M", "Ctrl+C", "Ctrl+V", "Ctrl+X", "Ctrl+A", "Ctrl+Z", "Shift+A", "Alt+F4", "Alt+Space", "Win+L", "Win+D"):
            ok, err, _canon = hotkeys.validate_hotkey(unsafe)
            self.assertFalse(ok, f"Debió rechazar combinación insegura: {unsafe}")
            self.assertTrue(err)

    def test_normalize_hotkey(self):
        self.assertEqual(hotkeys.normalize_hotkey("", "Ctrl+Alt+M"), "")
        self.assertEqual(hotkeys.normalize_hotkey("   ", "Ctrl+Alt+M"), "")
        self.assertEqual(hotkeys.normalize_hotkey(None, "Ctrl+Alt+M"), "Ctrl+Alt+M")
        self.assertEqual(hotkeys.normalize_hotkey("Ctrl+C", "Ctrl+Alt+M"), "Ctrl+Alt+M")
        self.assertEqual(hotkeys.normalize_hotkey("alt+ctrl+k", "Ctrl+Alt+M"), "Ctrl+Alt+K")


class TestGlobalHotkeyManager(unittest.TestCase):
    """Tests for GlobalHotkeyManager with mocked Win32 user32/kernel32 calls."""

    def test_apply_registrations_success_and_conflict(self):
        mock_u32 = MagicMock()
        mock_k32 = MagicMock()

        def fake_register(_hwnd, hk_id, _mods, _vk):
            return hk_id == hotkeys.ID_HOTKEY_OPEN_APP

        mock_u32.RegisterHotKey.side_effect = fake_register
        mock_k32.GetLastError.return_value = hotkeys.ERROR_HOTKEY_ALREADY_REGISTERED

        mgr = hotkeys.GlobalHotkeyManager(
            bindings={"open_app": "Ctrl+Alt+M", "convert_clipboard": "Ctrl+Alt+Shift+M"},
            enabled=True,
        )
        mgr.hwnd = 12345

        with patch.object(hotkeys, "user32", mock_u32), patch.object(hotkeys, "kernel32", mock_k32):
            mgr._apply_registrations_on_loop_thread()

        status = mgr.get_status()
        self.assertTrue(status["open_app"]["registered"])
        self.assertIsNone(status["open_app"]["error"])
        self.assertFalse(status["convert_clipboard"]["registered"])
        self.assertEqual(status["convert_clipboard"]["error"], "conflict")
        self.assertEqual(status["convert_clipboard"]["win32_error"], hotkeys.ERROR_HOTKEY_ALREADY_REGISTERED)

        # Verify MOD_NOREPEAT flag was passed
        call_args = mock_u32.RegisterHotKey.call_args_list[0][0]
        self.assertEqual(call_args[2], hotkeys.MOD_CONTROL | hotkeys.MOD_ALT | hotkeys.MOD_NOREPEAT)
        self.assertEqual(call_args[3], ord("M"))

    def test_wm_hotkey_dispatches_callback(self):
        triggered = []

        def on_convert():
            triggered.append("convert")

        mgr = hotkeys.GlobalHotkeyManager(on_convert_clipboard=on_convert)
        ret = mgr._window_proc(999, hotkeys.WM_HOTKEY, hotkeys.ID_HOTKEY_CONVERT_CLIPBOARD, 0)
        self.assertEqual(ret, 0)
        time.sleep(0.08)
        self.assertEqual(triggered, ["convert"])

    def test_disabled_unregisters_all(self):
        mock_u32 = MagicMock()
        mgr = hotkeys.GlobalHotkeyManager(enabled=False)
        mgr.hwnd = 12345
        mgr._registered_ids = [hotkeys.ID_HOTKEY_OPEN_APP, hotkeys.ID_HOTKEY_CONVERT_CLIPBOARD]

        with patch.object(hotkeys, "user32", mock_u32):
            mgr._apply_registrations_on_loop_thread()

        self.assertEqual(mock_u32.UnregisterHotKey.call_count, 2)
        mock_u32.RegisterHotKey.assert_not_called()
        status = mgr.get_status()
        self.assertFalse(status["open_app"]["enabled"])
        self.assertFalse(status["open_app"]["registered"])

    def test_update_hotkeys_when_stopped_updates_idle_status(self):
        mgr = hotkeys.GlobalHotkeyManager(enabled=True)
        status = mgr.update_hotkeys({"open_app": "Ctrl+Alt+K", "convert_clipboard": ""}, enabled=True)
        self.assertEqual(status["open_app"]["combo"], "Ctrl+Alt+K")
        self.assertFalse(status["open_app"]["registered"])
        self.assertEqual(status["convert_clipboard"]["combo"], "")


class TestAutostartAdapter(unittest.TestCase):
    """Tests for Windows HKCU Run autostart adapter with mocked winreg."""

    def test_build_autostart_command_quotes_spaces_and_adds_tray(self):
        spaced_dir = Path(r"C:\Users\Test User\My Apps\MarkdownToHTML_App")
        cmd = autostart.build_autostart_command(spaced_dir, python_exe=r"C:\Program Files\Python\pythonw.exe")
        self.assertIn('"C:\\Program Files\\Python\\pythonw.exe"', cmd)
        self.assertIn("markdown_to_html_app.py", cmd)
        self.assertTrue(cmd.endswith("--tray"))

    def test_build_autostart_command_prefers_native_launcher_when_present(self):
        with safe_temp_dir(prefix="md2html_auto_") as tmp_dir:
            mock_app = Path(tmp_dir)
            exe = mock_app / autostart.LAUNCHER_EXE_NAME
            exe.write_bytes(b"MZ")
            cmd = autostart.build_autostart_command(mock_app)
            self.assertEqual(cmd, f'"{exe.resolve()}" --tray')

    def test_set_and_check_autostart_mocked_winreg(self):
        store = {}

        class _FakeKey:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        fake_winreg = types.SimpleNamespace(
            HKEY_CURRENT_USER=object(),
            KEY_READ=1,
            KEY_SET_VALUE=2,
            REG_SZ=1,
            OpenKey=lambda *args, **kwargs: _FakeKey(),
            QueryValueEx=lambda _k, name: (store[name], 1) if name in store else (_ for _ in ()).throw(FileNotFoundError()),
            SetValueEx=lambda _k, name, _r, _t, val: store.__setitem__(name, val),
            DeleteValue=lambda _k, name: store.pop(name, None) if name in store else (_ for _ in ()).throw(FileNotFoundError()),
        )

        with patch.object(sys, "platform", "win32"), patch.dict(sys.modules, {"winreg": fake_winreg}):
            self.assertFalse(autostart.is_autostart_enabled())
            ok, err = autostart.set_autostart_enabled(True, APP_DIR)
            self.assertTrue(ok)
            self.assertIsNone(err)
            self.assertTrue(autostart.is_autostart_enabled())
            self.assertIn("--tray", store[autostart.DEFAULT_APP_RUN_NAME])

            ok2, err2 = autostart.set_autostart_enabled(False, APP_DIR)
            self.assertTrue(ok2)
            self.assertIsNone(err2)
            self.assertFalse(autostart.is_autostart_enabled())


class TestShortcutHotkeySync(unittest.TestCase):
    """Tests for Windows Shell .lnk hotkey conversion and native COM sync (zero PowerShell)."""

    def test_to_lnk_hotkey(self):
        self.assertEqual(shortcut_hotkey.to_lnk_hotkey("ctrl+alt+m"), "Ctrl+Alt+M")
        self.assertEqual(shortcut_hotkey.to_lnk_hotkey("Ctrl+Alt+Shift+F9"), "Ctrl+Alt+Shift+F9")
        # Win modifier and arrow/space keys are not supported by .lnk Hotkey
        self.assertEqual(shortcut_hotkey.to_lnk_hotkey("Win+Alt+M"), "")
        self.assertEqual(shortcut_hotkey.to_lnk_hotkey("Ctrl+Alt+Space"), "")
        self.assertEqual(shortcut_hotkey.to_lnk_hotkey(""), "")

    def test_sync_lnk_hotkeys_rejects_win_modifier_when_enabled(self):
        res = shortcut_hotkey.sync_lnk_hotkeys("Win+Alt+M", enabled=True)
        self.assertFalse(res["success"])
        self.assertIn("Win", res["error"])

    @unittest.skipUnless(sys.platform == "win32", "Pruebas COM exclusivas de Windows")
    def test_sync_lnk_hotkeys_native_com_in_isolated_dirs(self):
        from md2html.adapters.os_win32 import windows_installer

        with patch.object(windows_installer, "notify_item_updated"), safe_temp_dir(
            prefix="md2html_hk_com_"
        ) as tmp_dir:
            root = Path(tmp_dir)
            desktop = root / "Desktop"
            programs = root / "Programs"
            target = sys.executable

            desktop_lnk = desktop / windows_installer.SHORTCUT_FILENAME
            programs_lnk = programs / windows_installer.SHORTCUT_FILENAME
            windows_installer.create_or_update_shortcut(
                lnk_path=desktop_lnk,
                target_path=target,
                arguments="markdown_to_html_app.py",
                working_dir=str(root),
            )
            windows_installer.create_or_update_shortcut(
                lnk_path=programs_lnk,
                target_path=target,
                arguments="markdown_to_html_app.py",
                working_dir=str(root),
            )

            res = shortcut_hotkey.sync_lnk_hotkeys(
                "Ctrl+Alt+M",
                enabled=True,
                desktop_dir=desktop,
                programs_dir=programs,
            )
            self.assertTrue(res["success"], res.get("error"))
            self.assertEqual(res["updated"], 2)
            self.assertEqual(res["hotkey"], "Ctrl+Alt+M")
            self.assertEqual(windows_installer.read_shortcut(desktop_lnk)["hotkey"], "Ctrl+Alt+M")
            self.assertEqual(windows_installer.read_shortcut(programs_lnk)["hotkey"], "Ctrl+Alt+M")

            res_clear = shortcut_hotkey.sync_lnk_hotkeys(
                "Ctrl+Alt+M",
                enabled=False,
                desktop_dir=desktop,
                programs_dir=programs,
            )
            self.assertTrue(res_clear["success"], res_clear.get("error"))
            self.assertEqual(res_clear["updated"], 2)
            self.assertEqual(windows_installer.read_shortcut(desktop_lnk)["hotkey"], "")
            self.assertEqual(windows_installer.read_shortcut(programs_lnk)["hotkey"], "")


class TestLifecyclePendingUiAction(unittest.TestCase):
    """Tests for AppLifecycleState.enqueue_ui_action / consume_ui_action."""

    def test_enqueue_and_consume_one_shot(self):
        state = AppLifecycleState()
        self.assertIsNone(state.consume_ui_action())

        queued = state.enqueue_ui_action("paste_and_convert", ttl_seconds=10.0)
        self.assertEqual(queued["action"], "paste_and_convert")
        self.assertGreater(queued["id"], 0)

        consumed = state.consume_ui_action()
        self.assertEqual(consumed, queued)
        # One-shot: second consume returns None
        self.assertIsNone(state.consume_ui_action())

    def test_consume_expired_action_returns_none(self):
        state = AppLifecycleState()
        state.enqueue_ui_action("paste_and_convert", ttl_seconds=1.0)
        state.pending_ui_action["expires_at"] = time.time() - 5.0
        self.assertIsNone(state.consume_ui_action())


if __name__ == "__main__":
    unittest.main()
