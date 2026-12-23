// Native ultra-lightweight Windows GUI launcher for Markdown to HTML Desktop App.
// Compiled locally during installation via Windows' built-in .NET Framework csc.exe
// (strict C# 5 syntax for universal Windows 10/11 compatibility, zero external bloat).

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;

[assembly: AssemblyTitle("Markdown to HTML")]
[assembly: AssemblyDescription("Conversor de Markdown a HTML Ultraligero y Nativo")]
[assembly: AssemblyConfiguration("")]
[assembly: AssemblyCompany("Francisco Gutiérrez")]
[assembly: AssemblyProduct("Markdown to HTML")]
[assembly: AssemblyCopyright("Copyright © 2026 Francisco Gutiérrez")]
[assembly: AssemblyTrademark("")]
[assembly: AssemblyCulture("")]
[assembly: ComVisible(false)]
[assembly: AssemblyVersion("2.1.0.0")]
[assembly: AssemblyFileVersion("2.1.0.0")]

namespace MarkdownToHTML
{
    internal static class Program
    {
        private const string AppUserModelId = "MarkdownToHTML.DesktopApp";
        private const string AppDisplayName = "Markdown to HTML";
        private const uint MB_OK = 0x00000000;
        private const uint MB_ICONERROR = 0x00000010;

        [DllImport("shell32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        private static extern int SetCurrentProcessExplicitAppUserModelID(string appId);

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        private static extern int MessageBoxW(IntPtr hWnd, string text, string caption, uint type);

        [STAThread]
        private static int Main(string[] args)
        {
            try
            {
                SetCurrentProcessExplicitAppUserModelID(AppUserModelId);
            }
            catch
            {
            }

            string appDir = AppDomain.CurrentDomain.BaseDirectory;
            if (!string.IsNullOrEmpty(appDir))
            {
                appDir = appDir.TrimEnd('\\', '/');
            }
            string primaryPy = Path.Combine(appDir, "markdown_to_html_app.py");
            string legacyPy = Path.Combine(appDir, "app.py");
            string appPy = File.Exists(primaryPy) ? primaryPy : legacyPy;

            if (!File.Exists(appPy))
            {
                ShowError("No se encontró el archivo principal 'markdown_to_html_app.py' (ni 'app.py') en:\n" + appDir);
                return 1;
            }

            string extraPrefix;
            string pythonExe = FindPythonExecutable(out extraPrefix);
            if (string.IsNullOrEmpty(pythonExe))
            {
                ShowError(
                    "No se detectó Python 3.8+ instalado en este equipo.\n\n" +
                    "Ejecuta instalar.bat o instala Python desde python.org (o winget install Python.Python.3.12)."
                );
                return 2;
            }

            StringBuilder argBuilder = new StringBuilder();
            if (!string.IsNullOrEmpty(extraPrefix))
            {
                argBuilder.Append(extraPrefix);
                argBuilder.Append(' ');
            }
            argBuilder.Append(QuoteArgument(appPy));
            if (args != null)
            {
                for (int i = 0; i < args.Length; i++)
                {
                    argBuilder.Append(' ');
                    argBuilder.Append(QuoteArgument(args[i]));
                }
            }

            try
            {
                ProcessStartInfo psi = new ProcessStartInfo();
                psi.FileName = pythonExe;
                psi.Arguments = argBuilder.ToString();
                psi.WorkingDirectory = appDir;
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                try
                {
                    string selfExe = Assembly.GetExecutingAssembly().Location;
                    if (!string.IsNullOrEmpty(selfExe))
                    {
                        psi.EnvironmentVariables["MD2HTML_LAUNCHER_EXE"] = selfExe;
                    }
                }
                catch
                {
                }

                Process proc = Process.Start(psi);
                return proc != null ? 0 : 1;
            }
            catch (Exception ex)
            {
                ShowError("No se pudo iniciar Markdown to HTML:\n\n" + ex.Message);
                return 3;
            }
        }

        private static string FindPythonExecutable(out string extraPrefix)
        {
            extraPrefix = "";

            string exe = FindByName("pythonw.exe");
            if (!string.IsNullOrEmpty(exe))
            {
                return exe;
            }

            string pyw = FindPyLauncher("pyw.exe");
            if (!string.IsNullOrEmpty(pyw))
            {
                extraPrefix = "-3";
                return pyw;
            }

            string pyConsole = FindByName("python.exe");
            if (!string.IsNullOrEmpty(pyConsole))
            {
                return pyConsole;
            }

            return null;
        }

        private static string FindByName(string exeName)
        {
            List<string> candidates = new List<string>();
            string localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string programFiles = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles);
            string programFilesX86 = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86);

            // 1. Modern Python 3.14+ PyManager layout (%LOCALAPPDATA%\Python\pythoncore-*)
            AddMatchingDirectories(candidates, Path.Combine(localAppData, "Python"), "pythoncore-*", exeName);

            // 2. Classic user installation (%LOCALAPPDATA%\Programs\Python\Python*)
            AddMatchingDirectories(candidates, Path.Combine(localAppData, "Programs\\Python"), "Python*", exeName);

            // 3. System-wide installations
            AddMatchingDirectories(candidates, programFiles, "Python*", exeName);
            AddMatchingDirectories(candidates, programFilesX86, "Python*", exeName);

            // 4. PyManager direct binaries
            candidates.Add(Path.Combine(programFiles, "PyManager\\" + exeName));
            candidates.Add(Path.Combine(localAppData, "Programs\\PyManager\\" + exeName));

            for (int i = 0; i < candidates.Count; i++)
            {
                string cand = candidates[i];
                if (IsUsableBinary(cand))
                {
                    return cand;
                }
            }

            // 5. PATH lookup (skipping Microsoft Store zero-byte app execution aliases)
            return FindInPath(exeName);
        }

        private static string FindPyLauncher(string name)
        {
            string fromPath = FindInPath(name);
            if (!string.IsNullOrEmpty(fromPath))
            {
                return fromPath;
            }

            string winDir = Environment.GetFolderPath(Environment.SpecialFolder.Windows);
            string cand = Path.Combine(winDir, name);
            if (IsUsableBinary(cand))
            {
                return cand;
            }
            return null;
        }

        private static void AddMatchingDirectories(List<string> target, string baseDir, string pattern, string exeName)
        {
            if (string.IsNullOrEmpty(baseDir) || !Directory.Exists(baseDir))
            {
                return;
            }
            try
            {
                string[] dirs = Directory.GetDirectories(baseDir, pattern);
                Array.Sort(dirs, StringComparer.OrdinalIgnoreCase);
                // Prefer newest version first (descending sort)
                for (int i = dirs.Length - 1; i >= 0; i--)
                {
                    target.Add(Path.Combine(dirs[i], exeName));
                }
            }
            catch
            {
            }
        }

        private static string FindInPath(string exeName)
        {
            string pathEnv = Environment.GetEnvironmentVariable("PATH");
            if (string.IsNullOrEmpty(pathEnv))
            {
                return null;
            }
            string[] parts = pathEnv.Split(';');
            for (int i = 0; i < parts.Length; i++)
            {
                string dir = parts[i];
                if (string.IsNullOrEmpty(dir))
                {
                    continue;
                }
                dir = dir.Trim().Trim('"');
                if (string.IsNullOrEmpty(dir))
                {
                    continue;
                }
                try
                {
                    string candidate = Path.Combine(dir, exeName);
                    if (IsUsableBinary(candidate))
                    {
                        return candidate;
                    }
                }
                catch
                {
                }
            }
            return null;
        }

        private static bool IsUsableBinary(string path)
        {
            if (string.IsNullOrEmpty(path))
            {
                return false;
            }
            try
            {
                if (!File.Exists(path))
                {
                    return false;
                }
                // Skip Windows Store app execution alias stubs
                if (path.IndexOf("\\Microsoft\\WindowsApps\\", StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    FileInfo info = new FileInfo(path);
                    if (info.Length == 0)
                    {
                        return false;
                    }
                }
                return true;
            }
            catch
            {
                return false;
            }
        }

        private static string QuoteArgument(string arg)
        {
            if (string.IsNullOrEmpty(arg))
            {
                return "\"\"";
            }
            if (arg.IndexOfAny(new char[] { ' ', '\t', '"' }) < 0)
            {
                return arg;
            }
            StringBuilder sb = new StringBuilder();
            sb.Append('"');
            int backslashes = 0;
            for (int i = 0; i < arg.Length; i++)
            {
                char ch = arg[i];
                if (ch == '\\')
                {
                    backslashes++;
                }
                else if (ch == '"')
                {
                    sb.Append('\\', backslashes * 2 + 1);
                    sb.Append('"');
                    backslashes = 0;
                }
                else
                {
                    sb.Append('\\', backslashes);
                    sb.Append(ch);
                    backslashes = 0;
                }
            }
            sb.Append('\\', backslashes * 2);
            sb.Append('"');
            return sb.ToString();
        }

        private static void ShowError(string message)
        {
            try
            {
                MessageBoxW(IntPtr.Zero, message, AppDisplayName, MB_OK | MB_ICONERROR);
            }
            catch
            {
            }
        }
    }
}
