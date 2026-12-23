#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Tests for Installer, Uninstaller, and Distribution Mechanisms.
Validates zero-bloatware distribution, native COM shortcut management (zero PowerShell),
PE metadata of MarkdownToHTML.exe, path handling, and corporate hygiene.
"""

import ctypes
from ctypes import wintypes
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

# Ensure app directory is in sys.path
APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import md2html
from md2html.adapters.os_win32 import notifications, windows_installer
from tests.test_helpers import IsolatedEnvironmentTestCase


def _read_pe_version_info(exe_path: Path) -> dict:
    """Reads PE FileVersionInfo strings directly via Win32 version.dll (zero PowerShell)."""
    version_dll = ctypes.windll.version
    size = version_dll.GetFileVersionInfoSizeW(str(exe_path), None)
    if not size:
        raise OSError(f"GetFileVersionInfoSizeW returned 0 for {exe_path}")
    buf = ctypes.create_string_buffer(size)
    if not version_dll.GetFileVersionInfoW(str(exe_path), 0, size, buf):
        raise OSError(f"GetFileVersionInfoW failed for {exe_path}")

    lptr = ctypes.c_void_p()
    lsize = wintypes.UINT(0)
    if not version_dll.VerQueryValueW(
        buf, r"\VarFileInfo\Translation", ctypes.byref(lptr), ctypes.byref(lsize)
    ):
        raise OSError("VerQueryValueW(Translation) failed")
    lang, codepage = ctypes.cast(lptr, ctypes.POINTER(wintypes.WORD * 2)).contents
    prefix = f"\\StringFileInfo\\{lang:04x}{codepage:04x}"

    result = {}
    for key in ("FileDescription", "ProductName", "CompanyName", "FileVersion"):
        ptr = ctypes.c_void_p()
        vlen = wintypes.UINT(0)
        if version_dll.VerQueryValueW(
            buf, f"{prefix}\\{key}", ctypes.byref(ptr), ctypes.byref(vlen)
        ) and ptr.value:
            result[key] = ctypes.wstring_at(ptr.value)
        else:
            result[key] = ""
    return result


class TestInstallerAndDistributionIntegrity(IsolatedEnvironmentTestCase):
    """Pruebas de integridad de archivos y estructura de distribución."""

    def test_distribution_essential_files_present(self):
        """Verificar que todos los archivos esenciales existan y los retirados ya no."""
        essential_files = [
            APP_DIR / "instalar.bat",
            APP_DIR / "desinstalar.bat",
            APP_DIR / "run.bat",
            APP_DIR / "markdown_to_html_app.py",
            APP_DIR / "app.py",
            APP_DIR / "IT_SECURITY_OVERVIEW.md",
            APP_DIR / "md_engine.py",
            APP_DIR / "math_engine.py",
            APP_DIR / "tray_manager.py",
            APP_DIR / "config.template.json",
            APP_DIR / "ui" / "index.html",
            APP_DIR / "ui" / "styles.css",
            APP_DIR / "ui" / "app.js",
            APP_DIR / "md2html" / "__init__.py",
            APP_DIR / "md2html" / "core" / "models.py",
            APP_DIR / "md2html" / "core" / "ports.py",
            APP_DIR / "md2html" / "adapters" / "http" / "router.py",
            APP_DIR / "md2html" / "templates" / "loader.py",
            APP_DIR / "md2html" / "adapters" / "os_win32" / "notifications.py",
            APP_DIR / "md2html" / "adapters" / "os_win32" / "windows_installer.py",
            APP_DIR / "md2html" / "adapters" / "os_win32" / "launcher" / "MarkdownToHTML.cs",
            APP_DIR / "assets" / "app_icon.ico",
            APP_DIR / "assets" / "app_icon.png",
            APP_DIR / "assets" / "app_icon.svg",
            APP_DIR / "assets" / "app.manifest",
        ]
        for f in essential_files:
            self.assertTrue(f.exists(), f"El archivo esencial de distribución no existe: {f}")
            self.assertGreater(f.stat().st_size, 0, f"El archivo está vacío: {f}")

        self.assertFalse((APP_DIR / "launch.vbs").exists(), "launch.vbs debe haberse retirado")
        self.assertFalse(
            (APP_DIR / "install_shortcuts.ps1").exists(),
            "install_shortcuts.ps1 debe haberse retirado",
        )

    def test_app_icon_ico_is_true_multi_resolution(self):
        """Verificar que app_icon.ico incruste los 6 tamaños nativos (16, 24, 32, 48, 64, 256)."""
        import struct

        ico_bytes = (APP_DIR / "assets" / "app_icon.ico").read_bytes()
        reserved, ico_type, count = struct.unpack("<HHH", ico_bytes[:6])
        self.assertEqual(reserved, 0)
        self.assertEqual(ico_type, 1)
        self.assertEqual(count, 6)
        sizes = []
        total_payload = 0
        for i in range(count):
            entry = struct.unpack("<BBBBHHII", ico_bytes[6 + 16 * i : 6 + 16 * (i + 1)])
            sizes.append(entry[0] or 256)
            total_payload += entry[6]
        self.assertEqual(sizes, [16, 24, 32, 48, 64, 256])
        self.assertEqual(len(ico_bytes), 6 + 16 * count + total_payload)

    def test_instalar_bat_structure_and_safety(self):
        """Validar directivas críticas, ausencia de PowerShell y seguridad en instalar.bat."""
        bat_path = APP_DIR / "instalar.bat"
        content = bat_path.read_text(encoding="utf-8", errors="ignore")
        lower = content.lower()

        self.assertIn("chcp 65001", content)
        self.assertIn("%LOCALAPPDATA%\\Programs\\MarkdownToHTML_App", content)
        self.assertIn("pythonw", content)
        self.assertIn("python", content)
        self.assertIn("winget", content)
        self.assertIn("windows_installer.py", content)
        self.assertIn("markdown_to_html_app.py", content)
        self.assertIn(".git", content)
        self.assertIn("__pycache__", content)
        self.assertIn("config.json", content)
        # No PowerShell or ExecutionPolicy Bypass
        self.assertNotIn("powershell.exe", lower)
        self.assertNotIn("executionpolicy", lower)

    def test_desinstalar_bat_safety_and_preservation(self):
        """Validar que desinstalar.bat preserve documentos y no use PowerShell."""
        bat_path = APP_DIR / "desinstalar.bat"
        content = bat_path.read_text(encoding="utf-8", errors="ignore")
        lower = content.lower()

        self.assertIn("chcp 65001", content)
        self.assertIn("CONFIRM", content)
        self.assertIn("--uninstall", content)
        self.assertIn("windows_installer.py", content)
        self.assertTrue(
            "Descargas" in content or "Downloads" in content or "no seran eliminados" in content,
            "El desinstalador debe advertir que los documentos del usuario se preservan",
        )
        self.assertNotIn("powershell.exe", lower)
        self.assertNotIn("executionpolicy", lower)

    def test_config_template_is_pure_and_portable(self):
        """Asegurar que config.template.json no tenga rutas absolutas quemadas."""
        template_path = APP_DIR / "config.template.json"
        data = json.loads(template_path.read_text(encoding="utf-8"))
        self.assertEqual(
            data.get("root_dir"),
            "",
            "root_dir en la plantilla debe ser vacío para adaptarse a cada PC",
        )
        self.assertEqual(
            data.get("recent_conversions"),
            [],
            "El historial en la plantilla debe estar vacío",
        )

    def test_gitignore_protects_config_json(self):
        """Verificar que config.json esté en .gitignore para evitar fugas entre PCs."""
        gitignore_path = APP_DIR / ".gitignore"
        content = gitignore_path.read_text(encoding="utf-8")
        self.assertIn("config.json", content)


class TestShortcutsScriptExecution(unittest.TestCase):
    """Pruebas funcionales del instalador nativo COM (windows_installer.py) en Windows."""

    def test_windows_installer_cli_flags_declared(self):
        """Verificar que windows_installer.py declare los flags esperados."""
        parser = windows_installer._build_arg_parser()
        option_strings = {opt for action in parser._actions for opt in action.option_strings}
        for flag in (
            "--install",
            "--uninstall",
            "--quit-running",
            "--app-dir",
            "--hotkey",
            "--desktop-dir",
            "--programs-dir",
            "--skip-registry",
        ):
            self.assertIn(flag, option_strings)

    def test_hotkey_word_roundtrip(self):
        """Validar codificación/decodificación WORD de IShellLinkW."""
        for combo in ("Ctrl+Alt+M", "Ctrl+Alt+Shift+F9", "Alt+F4", "Ctrl+Shift+7"):
            word = windows_installer.hotkey_str_to_word(combo)
            self.assertGreater(word, 0)
            self.assertEqual(windows_installer.hotkey_word_to_str(word), combo)
        self.assertEqual(windows_installer.hotkey_str_to_word("Win+Alt+M"), 0)
        self.assertEqual(windows_installer.hotkey_word_to_str(0), "")

    @unittest.skipUnless(sys.platform == "win32", "Pruebas exclusivas para entorno Windows")
    def test_shortcuts_creation_and_removal_in_isolated_dirs(self):
        """Crear, leer y eliminar accesos directos .lnk via COM nativo en carpetas temporales."""
        with tempfile.TemporaryDirectory(prefix="md2html_sc_") as tmp_dir:
            temp_path = Path(tmp_dir)
            mock_desktop = temp_path / "Desktop"
            mock_programs = temp_path / "Programs"
            mock_app_dir = temp_path / "InstalledApp"
            mock_assets = mock_app_dir / "assets"

            mock_desktop.mkdir()
            mock_programs.mkdir()
            mock_assets.mkdir(parents=True)
            shutil.copy2(APP_DIR / "assets" / "app_icon.ico", mock_assets / "app_icon.ico")

            desktop_lnk = mock_desktop / windows_installer.SHORTCUT_FILENAME
            start_lnk = mock_programs / windows_installer.SHORTCUT_FILENAME
            for lnk in (desktop_lnk, start_lnk):
                windows_installer.create_or_update_shortcut(
                    lnk_path=lnk,
                    target_path=sys.executable,
                    arguments="markdown_to_html_app.py",
                    working_dir=str(mock_app_dir),
                    icon_path=str(mock_assets / "app_icon.ico"),
                    aumid=windows_installer.APP_AUMID,
                )

            self.assertTrue(desktop_lnk.exists())
            self.assertTrue(start_lnk.exists())

            info = windows_installer.read_shortcut(desktop_lnk)
            self.assertEqual(Path(info["target_path"]).resolve(), Path(sys.executable).resolve())
            self.assertEqual(info["arguments"], "markdown_to_html_app.py")
            self.assertEqual(Path(info["working_dir"]).resolve(), mock_app_dir.resolve())
            self.assertEqual(info["aumid"], windows_installer.APP_AUMID)

            uninst = windows_installer.uninstall_windows_integration(
                desktop_dir=mock_desktop,
                programs_dir=mock_programs,
                skip_registry=True,
            )
            self.assertTrue(uninst["success"])
            self.assertEqual(uninst["removed_shortcuts"], 2)
            self.assertFalse(desktop_lnk.exists())
            self.assertFalse(start_lnk.exists())

    @unittest.skipUnless(sys.platform == "win32", "Pruebas exclusivas para entorno Windows")
    def test_paths_with_spaces_handling(self):
        """Verificar manejo seguro de rutas con espacios en blanco en la instalación aislada."""
        with tempfile.TemporaryDirectory(prefix="md2html spaces test_") as tmp_dir:
            tmp_root = Path(tmp_dir)
            spaced_path = tmp_root / "Carpeta Con Espacios De Usuario"
            spaced_path.mkdir(parents=True)
            assets_dir = spaced_path / "assets"
            assets_dir.mkdir()
            shutil.copy2(APP_DIR / "assets" / "app_icon.ico", assets_dir / "app_icon.ico")
            mock_desktop = tmp_root / "Desktop"
            mock_programs = tmp_root / "Programs"

            res = windows_installer.install_windows_integration(
                app_dir=spaced_path,
                desktop_dir=mock_desktop,
                programs_dir=mock_programs,
                skip_registry=True,
            )
            self.assertTrue(res["success"])
            self.assertIsNone(res["launcher_exe"])
            self.assertEqual(res["target_args"], "markdown_to_html_app.py")
            self.assertTrue((mock_desktop / windows_installer.SHORTCUT_FILENAME).exists())
            self.assertTrue((mock_programs / windows_installer.SHORTCUT_FILENAME).exists())

    @unittest.skipUnless(sys.platform == "win32", "Pruebas exclusivas para entorno Windows")
    def test_native_launcher_compilation_pe_metadata_and_autostart(self):
        """Compilar MarkdownToHTML.exe vía csc.exe directo y validar PE metadata, .lnk y autostart."""
        from md2html.adapters.os_win32.autostart import build_autostart_command

        with tempfile.TemporaryDirectory(prefix="md2html_launcher_") as tmp_dir:
            tmp_root = Path(tmp_dir)
            mock_app = tmp_root / "App Dir"
            mock_assets = mock_app / "assets"
            mock_launcher_dir = mock_app / "md2html" / "adapters" / "os_win32" / "launcher"
            mock_desktop = tmp_root / "Desktop"
            mock_programs = tmp_root / "Programs"
            mock_assets.mkdir(parents=True)
            mock_launcher_dir.mkdir(parents=True)

            shutil.copy2(APP_DIR / "assets" / "app_icon.ico", mock_assets / "app_icon.ico")
            shutil.copy2(APP_DIR / "assets" / "app.manifest", mock_assets / "app.manifest")
            shutil.copy2(
                APP_DIR / "md2html" / "adapters" / "os_win32" / "launcher" / "MarkdownToHTML.cs",
                mock_launcher_dir / "MarkdownToHTML.cs",
            )

            res = windows_installer.install_windows_integration(
                app_dir=mock_app,
                desktop_dir=mock_desktop,
                programs_dir=mock_programs,
                skip_registry=True,
            )
            self.assertTrue(res["success"])

            exe_path = mock_app / "MarkdownToHTML.exe"
            self.assertTrue(exe_path.is_file(), "MarkdownToHTML.exe debe compilarse en el destino")

            meta = _read_pe_version_info(exe_path)
            self.assertEqual(meta["FileDescription"], "Markdown to HTML")
            self.assertEqual(meta["ProductName"], "Markdown to HTML")
            self.assertEqual(meta["CompanyName"], "Francisco Gutiérrez")
            self.assertEqual(meta["FileVersion"], f"{md2html.__version__}.0")

            lnk_info = windows_installer.read_shortcut(
                mock_desktop / windows_installer.SHORTCUT_FILENAME
            )
            self.assertEqual(Path(lnk_info["target_path"]).resolve(), exe_path.resolve())
            self.assertEqual(lnk_info["aumid"], windows_installer.APP_AUMID)

            auto_cmd = build_autostart_command(mock_app)
            self.assertEqual(auto_cmd, f'"{exe_path.resolve()}" --tray')

    def test_app_version_synchronized_across_all_distribution_files(self):
        """Ensure SemVer version matches across package, installer, notifications, launcher, manifest, and changelog."""
        ver = md2html.__version__
        self.assertRegex(ver, r"^\d+\.\d+\.\d+$")

        self.assertEqual(windows_installer.APP_VERSION, ver)
        self.assertEqual(notifications.APP_VERSION, ver)

        cs_text = (
            APP_DIR / "md2html" / "adapters" / "os_win32" / "launcher" / "MarkdownToHTML.cs"
        ).read_text(encoding="utf-8")
        self.assertIn(f'[assembly: AssemblyVersion("{ver}.0")]', cs_text)
        self.assertIn(f'[assembly: AssemblyFileVersion("{ver}.0")]', cs_text)
        self.assertIn("markdown_to_html_app.py", cs_text)
        self.assertIn("app.py", cs_text)

        manifest_text = (APP_DIR / "assets" / "app.manifest").read_text(encoding="utf-8")
        self.assertIn(f'version="{ver}.0"', manifest_text)

        changelog_path = APP_DIR / "CHANGELOG.md"
        self.assertTrue(changelog_path.is_file(), "CHANGELOG.md debe existir en la raíz")
        changelog_text = changelog_path.read_text(encoding="utf-8")
        self.assertIn(f"## [{ver}]", changelog_text)

    @unittest.skipUnless(sys.platform == "win32", "Pruebas exclusivas para entorno Windows")
    def test_install_shortcuts_preserves_config_and_existing_lnk_hotkey(self):
        """Verificar que windows_installer preserve el atajo .lnk desde config.json junto con AUMID."""
        with tempfile.TemporaryDirectory(prefix="md2html_hk_") as tmp_dir:
            tmp_root = Path(tmp_dir)
            mock_app = tmp_root / "App"
            mock_assets = mock_app / "assets"
            mock_desktop = tmp_root / "Desktop"
            mock_programs = tmp_root / "Programs"
            mock_assets.mkdir(parents=True)
            shutil.copy2(APP_DIR / "assets" / "app_icon.ico", mock_assets / "app_icon.ico")
            (mock_app / "config.json").write_text(
                json.dumps(
                    {
                        "shortcut_lnk_hotkey_enabled": True,
                        "hotkey_open_app": "Ctrl+Alt+M",
                    }
                ),
                encoding="utf-8",
            )

            res = windows_installer.install_windows_integration(
                app_dir=mock_app,
                desktop_dir=mock_desktop,
                programs_dir=mock_programs,
                skip_registry=True,
            )
            self.assertTrue(res["success"])

            for lnk in (
                mock_desktop / windows_installer.SHORTCUT_FILENAME,
                mock_programs / windows_installer.SHORTCUT_FILENAME,
            ):
                info = windows_installer.read_shortcut(lnk)
                self.assertEqual(info["hotkey"], "Ctrl+Alt+M")
                self.assertEqual(info["aumid"], windows_installer.APP_AUMID)

    @unittest.skipUnless(sys.platform == "win32", "Pruebas exclusivas para entorno Windows")
    def test_uninstall_is_idempotent(self):
        """Asegurar que ejecutar uninstall múltiples veces consecutivas en dirs aislados no lance error."""
        with tempfile.TemporaryDirectory(prefix="md2html_uninst_") as tmp_dir:
            tmp_root = Path(tmp_dir)
            mock_desktop = tmp_root / "Desktop"
            mock_programs = tmp_root / "Programs"
            mock_desktop.mkdir()
            mock_programs.mkdir()

            res1 = windows_installer.uninstall_windows_integration(
                desktop_dir=mock_desktop,
                programs_dir=mock_programs,
                skip_registry=True,
            )
            res2 = windows_installer.uninstall_windows_integration(
                desktop_dir=mock_desktop,
                programs_dir=mock_programs,
                skip_registry=True,
            )
            self.assertTrue(res1["success"])
            self.assertTrue(res2["success"])
            self.assertEqual(res1["removed_shortcuts"], 0)
            self.assertEqual(res2["removed_shortcuts"], 0)


if __name__ == "__main__":
    unittest.main()
