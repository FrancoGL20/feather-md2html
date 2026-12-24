#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Tests unitarios para el administrador del System Tray (tray_manager.py).
Valida estructuras Win32, ciclo de vida de hilos, callbacks y notificaciones sin bloatware.
"""

import sys
import time
import ctypes
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import tray_manager


class TestTrayManager(unittest.TestCase):
    def setUp(self):
        self.icon_path = APP_DIR / "assets" / "app_icon.ico"
        self.log_messages = []

    def _log(self, msg):
        self.log_messages.append(msg)

    def test_tray_structures_and_sizes(self):
        """Valida que las estructuras ctypes tengan tamaños correctos de 64-bit en Windows."""
        self.assertEqual(ctypes.sizeof(tray_manager.GUID), 16)
        self.assertEqual(ctypes.sizeof(tray_manager._UnionU), 4)
        # En Windows de 64 bits, NOTIFYICONDATAW mide exactamente 976 bytes
        is_64bit = sys.maxsize > 2**32
        if is_64bit:
            self.assertEqual(ctypes.sizeof(tray_manager.NOTIFYICONDATAW), 976)
        self.assertGreater(ctypes.sizeof(tray_manager.WNDCLASSEXW), 0)

    def test_tray_initialization(self):
        """Valida inicialización correcta de TrayManager con parámetros y límites de tooltip."""
        long_tooltip = "A" * 200
        tray = tray_manager.TrayManager(
            icon_path=self.icon_path,
            tooltip=long_tooltip,
            log_callback=self._log
        )
        self.assertEqual(len(tray.tooltip), 127, "El tooltip debe truncarse al límite de 128 chars")
        self.assertFalse(tray.is_running)
        self.assertFalse(tray.is_icon_added)

    def test_tray_lifecycle_start_and_stop(self):
        """Valida el inicio del hilo de mensajes y su detención limpia."""
        tray = tray_manager.TrayManager(
            icon_path=self.icon_path,
            tooltip="Test Lifecycle",
            log_callback=self._log
        )
        tray.start()
        time.sleep(0.15)
        self.assertTrue(tray.is_running, "El hilo de la bandeja debe reportar is_running=True")

        tray.stop()
        time.sleep(0.15)
        self.assertFalse(tray.is_running, "El hilo de la bandeja debe reportar is_running=False tras stop()")

    def test_callbacks_dispatch_in_threads(self):
        """Valida que los callbacks se ejecuten de forma asíncrona en hilos daemon."""
        events = []

        def sample_callback():
            events.append("called")

        tray = tray_manager.TrayManager(
            icon_path=self.icon_path,
            on_open_app=sample_callback,
            log_callback=self._log
        )
        tray._dispatch_callback(tray.on_open_app)
        time.sleep(0.1)
        self.assertIn("called", events)

    def test_show_balloon_defensive(self):
        """Valida que show_balloon maneje de forma segura entornos sin bandeja visible."""
        tray = tray_manager.TrayManager(
            icon_path=self.icon_path,
            log_callback=self._log
        )
        # Sin icono añadido, show_balloon debe retornar False sin lanzar excepción
        res = tray.show_balloon("Título", "Mensaje de prueba")
        self.assertFalse(res)

    def test_icon_fallback_when_file_missing(self):
        """Valida que un archivo de icono no existente no lance excepción y use fallback."""
        fake_icon = APP_DIR / "assets" / "non_existent_icon.ico"
        tray = tray_manager.TrayManager(
            icon_path=fake_icon,
            log_callback=self._log
        )
        hicon = tray._load_icon()
        self.assertIsNotNone(hicon)
        self.assertNotEqual(hicon, 0)
        # Limpieza
        tray_manager.user32.DestroyIcon(hicon)


    def test_tray_self_healing_reregisters_dropped_icon(self):
        """Valida que el temporizador de salud re-registre un icono descartado por Explorer."""
        tray = tray_manager.TrayManager(icon_path=self.icon_path, log_callback=self._log)
        # Sin ventana oculta, la verificación debe ser un no-op seguro
        tray._ensure_tray_icon()
        self.assertFalse(tray.is_icon_added)

        tray.start()
        time.sleep(0.3)
        try:
            if not tray.is_icon_added:
                self.skipTest("Bandeja de Windows no disponible en este entorno")
            # Simula que Explorer descartó el icono sin avisar
            tray_manager.shell32.Shell_NotifyIconW(
                tray_manager.NIM_DELETE, ctypes.byref(tray._create_notify_icon_data())
            )
            tray._ensure_tray_icon()
            self.assertTrue(tray.is_icon_added)
            self.assertTrue(any("Re-registrando" in m for m in self.log_messages))
        finally:
            tray.stop()

    def test_convert_clipboard_callback_and_wm_command(self):
        """Valida que ID_MENU_CONVERT_CLIPBOARD despache on_convert_clipboard."""
        events = []
        tray = tray_manager.TrayManager(
            icon_path=self.icon_path,
            on_convert_clipboard=lambda: events.append("convert_clipboard"),
            log_callback=self._log,
        )
        from md2html.adapters.os_win32.system_tray import ID_MENU_CONVERT_CLIPBOARD, WM_COMMAND

        ret = tray._window_proc(0, WM_COMMAND, ID_MENU_CONVERT_CLIPBOARD, 0)
        self.assertEqual(ret, 0)
        time.sleep(0.08)
        self.assertEqual(events, ["convert_clipboard"])

    def test_custom_balloon_constants_and_hballoon_icon_usage(self):
        """Valida que el fallback de globo use NIIF_USER|NIIF_LARGE_ICON y nunca NIIF_INFO."""
        from md2html.adapters.os_win32.system_tray import NIIF_LARGE_ICON, NIIF_USER

        self.assertEqual(NIIF_USER, 0x00000004)
        self.assertEqual(NIIF_LARGE_ICON, 0x00000020)

        tray = tray_manager.TrayManager(icon_path=self.icon_path, log_callback=self._log)
        tray._is_icon_added = True
        tray.hwnd = 1234
        tray.hicon = 5678
        tray.hballoon_icon = 9999

        captured = {}

        def fake_notify(msg, p_nid):
            captured["flags"] = p_nid._obj.dwInfoFlags
            captured["hBalloonIcon"] = p_nid._obj.hBalloonIcon
            captured["title"] = p_nid._obj.szInfoTitle
            return 1

        with patch.object(tray_manager.shell32, "Shell_NotifyIconW", side_effect=fake_notify):
            ok = tray.show_balloon("HTML generado", "Demo", _skip_toast=True)

        self.assertTrue(ok)
        self.assertEqual(captured["flags"], NIIF_USER | NIIF_LARGE_ICON)
        self.assertEqual(captured["hBalloonIcon"], 9999)

    def test_balloon_attribution_and_user_click_opens_url(self):
        """Valida atribución en el cuerpo y apertura de launch_url con NIN_BALLOONUSERCLICK."""
        from md2html.adapters.os_win32.system_tray import (
            NIN_BALLOONTIMEOUT,
            NIN_BALLOONUSERCLICK,
            WM_TRAY_CALLBACK,
        )

        tray = tray_manager.TrayManager(icon_path=self.icon_path, log_callback=self._log)
        tray._is_icon_added = True
        tray.hwnd = 1234
        tray.hicon = 5678
        tray.hballoon_icon = 9999

        captured = {}

        def fake_notify(_msg, p_nid):
            captured["info"] = p_nid._obj.szInfo
            return 1

        target_url = "file:///C:/Docs/report.html"
        with patch.object(tray_manager.shell32, "Shell_NotifyIconW", side_effect=fake_notify):
            ok = tray.show_balloon(
                "HTML generado",
                "Reporte",
                attribution="42 ms · Biblioteca actualizada",
                launch_url=target_url,
            )
        self.assertTrue(ok)
        self.assertEqual(captured["info"], "Reporte\n42 ms · Biblioteca actualizada")

        with patch("webbrowser.open", return_value=True) as mock_open:
            ret = tray._window_proc(0, WM_TRAY_CALLBACK, 0, NIN_BALLOONUSERCLICK)
            self.assertEqual(ret, 0)
            time.sleep(0.08)
            mock_open.assert_called_once_with(target_url)

            # Second click must not re-open cleared URL
            tray._window_proc(0, WM_TRAY_CALLBACK, 0, NIN_BALLOONUSERCLICK)
            time.sleep(0.05)
            mock_open.assert_called_once()

        # Timeout clears pending URL so a later click does nothing
        with patch.object(tray_manager.shell32, "Shell_NotifyIconW", side_effect=fake_notify):
            tray.show_balloon("HTML generado", "Otro", launch_url="file:///C:/Docs/other.html")
        tray._window_proc(0, WM_TRAY_CALLBACK, 0, NIN_BALLOONTIMEOUT)
        with patch("webbrowser.open", return_value=True) as mock_open2:
            tray._window_proc(0, WM_TRAY_CALLBACK, 0, NIN_BALLOONUSERCLICK)
            time.sleep(0.05)
            mock_open2.assert_not_called()

    def test_notifications_in_process_and_no_powershell(self):
        """Valida entrega directa en bandeja sin powershell.exe ni -EncodedCommand."""
        import md2html
        from md2html.adapters.os_win32.notifications import (
            APP_AUMID,
            APP_DISPLAY_NAME,
            APP_PUBLISHER,
            APP_VERSION,
            build_toast_xml,
            show_native_notification,
        )

        self.assertEqual(APP_AUMID, "MarkdownToHTML.DesktopApp")
        self.assertEqual(APP_DISPLAY_NAME, "Markdown to HTML")
        self.assertEqual(APP_PUBLISHER, "Francisco Gutiérrez")
        self.assertEqual(APP_VERSION, md2html.__version__)

        xml_out = build_toast_xml(
            title='HTML <generado> & "listo"',
            message="A" * 250,
            attribution="105 ms · Biblioteca actualizada",
            launch_url='file:///C:/Docs/test"1.html',
            silent=True,
        )
        self.assertIn('HTML &lt;generado&gt; &amp; "listo"', xml_out)
        self.assertIn('activationType="protocol"', xml_out)
        self.assertIn('launch="file:///C:/Docs/test&quot;1.html"', xml_out)
        self.assertIn('placement="attribution"', xml_out)
        self.assertIn('<audio silent="true"/>', xml_out)
        self.assertIn("…", xml_out)

        fallback_mock = MagicMock()
        fallback_mock.show_balloon.return_value = True
        ok = show_native_notification(
            title="Título",
            message="Mensaje",
            attribution="42 ms",
            launch_url="file:///C:/Docs/demo.html",
            fallback_tray=fallback_mock,
            async_dispatch=False,
        )
        self.assertTrue(ok)
        fallback_mock.show_balloon.assert_called_once_with(
            title="Título",
            message="Mensaje",
            attribution="42 ms",
            launch_url="file:///C:/Docs/demo.html",
        )

        self.assertFalse(
            show_native_notification(
                title="Sin bandeja",
                message="Mensaje",
                fallback_tray=None,
                async_dispatch=False,
            )
        )

        notif_src = (
            APP_DIR / "md2html" / "adapters" / "os_win32" / "notifications.py"
        ).read_text(encoding="utf-8").lower()
        self.assertNotIn("powershell", notif_src)
        self.assertNotIn("encodedcommand", notif_src)


if __name__ == "__main__":
    unittest.main()
