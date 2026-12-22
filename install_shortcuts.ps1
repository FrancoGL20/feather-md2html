param(
    [string]$AppDirectory = "",
    [string]$Hotkey = "",
    [string]$DesktopDir = "",
    [string]$ProgramsDir = "",
    [switch]$SkipRegistry,
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"

$AppAumid = "MarkdownToHTML.DesktopApp"
$AppDisplayName = "Markdown to HTML"
$AppPublisher = "Francisco Gutiérrez"
$AppVersion = "2.1.0"
$RunValueName = "MarkdownToHTML_App"
$LauncherName = "MarkdownToHTML.exe"

$desktopPath = if ($DesktopDir) { $DesktopDir } else { [Environment]::GetFolderPath("Desktop") }
$desktopLnk = Join-Path $desktopPath "Markdown to HTML.lnk"

$programsPath = if ($ProgramsDir) { $ProgramsDir } else { [Environment]::GetFolderPath("Programs") }
$startLnk = Join-Path $programsPath "Markdown to HTML.lnk"

function Ensure-ShellHelpers {
    if ("Md2HtmlShellHelper" -as [type]) {
        return
    }
    $source = @"
using System;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;

public static class Md2HtmlShellHelper
{
    [StructLayout(LayoutKind.Sequential, Pack = 4)]
    private struct PROPERTYKEY
    {
        public Guid fmtid;
        public uint pid;
    }

    [StructLayout(LayoutKind.Explicit)]
    private struct PROPVARIANT
    {
        [FieldOffset(0)] public ushort vt;
        [FieldOffset(8)] public IntPtr pwszVal;
    }

    [ComImport]
    [Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")]
    [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IPropertyStore
    {
        uint GetCount(out uint cProps);
        uint GetAt(uint iProp, out PROPERTYKEY pkey);
        uint GetValue(ref PROPERTYKEY key, out PROPVARIANT pv);
        uint SetValue(ref PROPERTYKEY key, ref PROPVARIANT pv);
        uint Commit();
    }

    [ComImport]
    [Guid("00021401-0000-0000-C000-000000000046")]
    private class ShellLink { }

    [DllImport("shell32.dll")]
    private static extern void SHChangeNotify(uint wEventId, uint uFlags, IntPtr dwItem1, IntPtr dwItem2);

    [DllImport("ole32.dll")]
    private static extern int PropVariantClear(ref PROPVARIANT pvar);

    public static bool SetShortcutAumid(string lnkPath, string aumid)
    {
        if (string.IsNullOrEmpty(lnkPath) || string.IsNullOrEmpty(aumid))
        {
            return false;
        }
        object link = null;
        try
        {
            link = new ShellLink();
            IPersistFile pf = (IPersistFile)link;
            pf.Load(lnkPath, 2); // STGM_READWRITE

            IPropertyStore store = (IPropertyStore)link;
            PROPERTYKEY pkey = new PROPERTYKEY
            {
                fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"),
                pid = 5 // PKEY_AppUserModel_ID
            };

            PROPVARIANT pv = new PROPVARIANT();
            pv.vt = 31; // VT_LPWSTR
            pv.pwszVal = Marshal.StringToCoTaskMemUni(aumid);
            try
            {
                uint hrSet = store.SetValue(ref pkey, ref pv);
                if (hrSet == 0)
                {
                    store.Commit();
                    pf.Save(lnkPath, true);
                    return true;
                }
                return false;
            }
            finally
            {
                PropVariantClear(ref pv);
            }
        }
        catch
        {
            return false;
        }
        finally
        {
            if (link != null && Marshal.IsComObject(link))
            {
                Marshal.ReleaseComObject(link);
            }
        }
    }

    [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
    private static extern void SHChangeNotify(uint wEventId, uint uFlags, string dwItem1, IntPtr dwItem2);

    public static void NotifyItemUpdated(string path)
    {
        if (string.IsNullOrEmpty(path))
        {
            return;
        }
        try
        {
            // SHCNE_UPDATEITEM = 0x00002000, SHCNF_PATHW = 0x0005
            SHChangeNotify(0x00002000, 0x0005, path, IntPtr.Zero);
        }
        catch
        {
        }
    }

    public static void NotifyShellChanged()
    {
        try
        {
            // SHCNE_ASSOCCHANGED = 0x08000000, SHCNF_IDLIST = 0x0000
            SHChangeNotify(0x08000000, 0x0000, IntPtr.Zero, IntPtr.Zero);
        }
        catch
        {
        }
    }
}
"@
    Add-Type -TypeDefinition $source -Language CSharp -ErrorAction Stop | Out-Null
}

function Build-NativeLauncher([string]$TargetAppDir, [string]$IconPath) {
    $csPath = Join-Path $TargetAppDir "md2html\adapters\os_win32\launcher\MarkdownToHTML.cs"
    if (-not (Test-Path $csPath)) {
        return $null
    }

    $cscCandidates = @(
        "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe",
        "$env:WINDIR\Microsoft.NET\Framework\v4.0.30319\csc.exe"
    )
    $csc = $null
    foreach ($cand in $cscCandidates) {
        if ($cand -and (Test-Path $cand)) {
            $csc = $cand
            break
        }
    }
    if (-not $csc) {
        Write-Warning "No se encontro csc.exe de .NET Framework 4.x; se usara pythonw.exe como fallback."
        return $null
    }

    $outExe = Join-Path $TargetAppDir $LauncherName
    $manifestPath = Join-Path $TargetAppDir "assets\app.manifest"

    $cscArgs = @(
        "/nologo",
        "/optimize+",
        "/target:winexe",
        "/utf8output",
        "/out:$outExe"
    )
    if (Test-Path $IconPath) {
        $cscArgs += "/win32icon:$IconPath"
    }
    if (Test-Path $manifestPath) {
        $cscArgs += "/win32manifest:$manifestPath"
    }
    $cscArgs += $csPath

    $compileOutput = & $csc $cscArgs 2>&1
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $outExe)) {
        Write-Warning "No se pudo compilar ${LauncherName}: $($compileOutput -join ' ')"
        return $null
    }

    Write-Host "Lanzador nativo compilado: $outExe"
    return $outExe
}

function Find-PythonWindowless {
    # Intento 1: Rutas modernas Python 3.14+ PyManager (%LOCALAPPDATA%\Python\pythoncore-*)
    $searchPaths = @(
        "$env:LOCALAPPDATA\Python\pythoncore-*\pythonw.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python*\pythonw.exe",
        "C:\Program Files\Python*\pythonw.exe",
        "C:\Program Files (x86)\Python*\pythonw.exe",
        "C:\Program Files\PyManager\pythonw.exe",
        "$env:ProgramFiles\Python*\pythonw.exe"
    )
    foreach ($p in $searchPaths) {
        $found = Get-Item $p -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1
        if ($found) {
            return $found.FullName
        }
    }

    # Intento 2: En PATH del sistema (omitiendo stub de Microsoft Store)
    $cmd = Get-Command pythonw -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -and ($cmd.Source -notlike "*\Microsoft\WindowsApps\*")) {
        return $cmd.Source
    }

    # Intento 3: Fallback a python.exe en PATH
    $cmdPy = Get-Command python -ErrorAction SilentlyContinue
    if ($cmdPy -and $cmdPy.Source -and ($cmdPy.Source -notlike "*\Microsoft\WindowsApps\*")) {
        return $cmdPy.Source
    }

    return $null
}

# 1. Modo Desinstalacion
if ($Uninstall) {
    if (-not $SkipRegistry) {
        $runKeyPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
        if (Test-Path $runKeyPath) {
            Remove-ItemProperty -Path $runKeyPath -Name $RunValueName -ErrorAction SilentlyContinue
        }

        $aumidKeyPath = "HKCU:\Software\Classes\AppUserModelId\$AppAumid"
        if (Test-Path $aumidKeyPath) {
            Remove-Item -Path $aumidKeyPath -Recurse -Force -ErrorAction SilentlyContinue
        }

        $uninstallKeyPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$RunValueName"
        if (Test-Path $uninstallKeyPath) {
            Remove-Item -Path $uninstallKeyPath -Recurse -Force -ErrorAction SilentlyContinue
        }

        $appPathsKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\App Paths\$LauncherName"
        if (Test-Path $appPathsKey) {
            Remove-Item -Path $appPathsKey -Recurse -Force -ErrorAction SilentlyContinue
        }
    }

    $removed = 0
    if (Test-Path $desktopLnk) {
        Remove-Item -Path $desktopLnk -Force -ErrorAction SilentlyContinue
        Write-Output "Acceso directo en Escritorio eliminado."
        $removed++
    }
    if (Test-Path $startLnk) {
        Remove-Item -Path $startLnk -Force -ErrorAction SilentlyContinue
        Write-Output "Acceso directo en Menu Inicio eliminado."
        $removed++
    }
    if ($removed -eq 0) {
        Write-Output "No se encontraron accesos directos previos para eliminar."
    }

    if (-not $SkipRegistry) {
        try {
            Ensure-ShellHelpers
            [Md2HtmlShellHelper]::NotifyShellChanged()
        }
        catch {
        }
    }
    exit 0
}

# 2. Modo Instalacion / Compilacion de lanzador / Accesos directos / Registro Windows
if ($AppDirectory -and (Test-Path $AppDirectory)) {
    $appDir = (Resolve-Path $AppDirectory).Path
} else {
    $appDir = Split-Path -Parent $MyInvocation.MyCommand.Path
}

$icoPath = Join-Path $appDir "assets\app_icon.ico"
$pngPath = Join-Path $appDir "assets\app_icon.png"

$launcherExe = Build-NativeLauncher -TargetAppDir $appDir -IconPath $icoPath
$pythonw = $null
if (-not $launcherExe) {
    $pythonw = Find-PythonWindowless
    if (-not $pythonw) {
        Write-Error "No se encontro pythonw.exe ni python.exe en el sistema."
        exit 1
    }
}

$targetExe = if ($launcherExe) { $launcherExe } else { $pythonw }
$targetArgs = if ($launcherExe) { "" } else { "app.py" }
$iconLoc = if ($launcherExe) { "$launcherExe,0" } elseif (Test-Path $icoPath) { "$icoPath,0" } else { "" }

if (-not (Test-Path $desktopPath)) { New-Item -ItemType Directory -Path $desktopPath -Force | Out-Null }
if (-not (Test-Path $programsPath)) { New-Item -ItemType Directory -Path $programsPath -Force | Out-Null }

$wshShell = New-Object -ComObject WScript.Shell

# Resolver atajo .lnk efectivo:
# 1) Parametro -Hotkey explicito
# 2) config.json (si shortcut_lnk_hotkey_enabled == true y no usa Win)
# 3) Atajo existente en los accesos directos previos (.lnk)
$effectiveHotkey = ""
if ($Hotkey -and $Hotkey.Trim().Length -gt 0) {
    $effectiveHotkey = $Hotkey.Trim()
} else {
    $cfgPath = Join-Path $appDir "config.json"
    if (Test-Path $cfgPath) {
        try {
            $cfg = Get-Content -Path $cfgPath -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($cfg.shortcut_lnk_hotkey_enabled -eq $true -and $cfg.hotkey_open_app) {
                $candidate = ([string]$cfg.hotkey_open_app).Trim()
                if ($candidate -and ($candidate -notmatch "(?i)(^|\+)\s*(win|windows|meta|super)\s*(\+|$)")) {
                    $effectiveHotkey = $candidate
                }
            }
        }
        catch {
            Write-Warning "No se pudo leer hotkey desde config.json: $_"
        }
    }
    if (-not $effectiveHotkey) {
        foreach ($existingLnk in @($desktopLnk, $startLnk)) {
            if (Test-Path $existingLnk) {
                try {
                    $existingHk = ($wshShell.CreateShortcut($existingLnk)).Hotkey
                    if ($existingHk -and $existingHk.Trim().Length -gt 0) {
                        $effectiveHotkey = $existingHk.Trim()
                        break
                    }
                }
                catch {
                }
            }
        }
    }
}

# Desktop Shortcut
$shortcut = $wshShell.CreateShortcut($desktopLnk)
$shortcut.TargetPath = $targetExe
$shortcut.Arguments = $targetArgs
$shortcut.WorkingDirectory = $appDir
$shortcut.Description = "Conversor de Markdown a HTML Ultraligero y Nativo"
if ($iconLoc) {
    $shortcut.IconLocation = $iconLoc
}
if ($effectiveHotkey) {
    $shortcut.Hotkey = $effectiveHotkey
}
$shortcut.Save()
Write-Output "Acceso directo en Escritorio creado: $desktopLnk"

# Start Menu Programs Shortcut
$startShortcut = $wshShell.CreateShortcut($startLnk)
$startShortcut.TargetPath = $targetExe
$startShortcut.Arguments = $targetArgs
$startShortcut.WorkingDirectory = $appDir
$startShortcut.Description = "Conversor de Markdown a HTML Ultraligero y Nativo"
if ($iconLoc) {
    $startShortcut.IconLocation = $iconLoc
}
if ($effectiveHotkey) {
    $startShortcut.Hotkey = $effectiveHotkey
}
$startShortcut.Save()
Write-Output "Acceso directo en Menu Inicio creado: $startLnk"

# Estampar AppUserModelID en ambos accesos directos (.lnk) para agrupar ventana y notificaciones
try {
    Ensure-ShellHelpers
    [void][Md2HtmlShellHelper]::SetShortcutAumid($desktopLnk, $AppAumid)
    [void][Md2HtmlShellHelper]::SetShortcutAumid($startLnk, $AppAumid)

    if ($effectiveHotkey) {
        foreach ($lnkPath in @($desktopLnk, $startLnk)) {
            $checkSc = $wshShell.CreateShortcut($lnkPath)
            if (-not $checkSc.Hotkey -or $checkSc.Hotkey.Trim().Length -eq 0) {
                $checkSc.Hotkey = $effectiveHotkey
                $checkSc.Save()
            }
        }
    }

    [Md2HtmlShellHelper]::NotifyItemUpdated($desktopLnk)
    [Md2HtmlShellHelper]::NotifyItemUpdated($startLnk)
}
catch {
    Write-Warning "No se pudo estampar AppUserModelID en los accesos directos: $_"
}

# 3. Registro de identidad nativa de Windows (HKCU, cero permisos de Administrador)
if (-not $SkipRegistry) {
    # 3a. AppUserModelId (Notificaciones nativas Windows 10/11 con nombre e icono propios)
    $aumidKeyPath = "HKCU:\Software\Classes\AppUserModelId\$AppAumid"
    New-Item -Path $aumidKeyPath -Force | Out-Null
    Set-ItemProperty -Path $aumidKeyPath -Name "DisplayName" -Value $AppDisplayName -Type String
    Set-ItemProperty -Path $aumidKeyPath -Name "IconBackgroundColor" -Value "0" -Type String
    Set-ItemProperty -Path $aumidKeyPath -Name "ShowInSettings" -Value 1 -Type DWord
    if (Test-Path $pngPath) {
        Set-ItemProperty -Path $aumidKeyPath -Name "IconUri" -Value $pngPath -Type String
    } elseif (Test-Path $icoPath) {
        Set-ItemProperty -Path $aumidKeyPath -Name "IconUri" -Value $icoPath -Type String
    }
    Write-Output "AppUserModelID registrado: $AppAumid"

    # 3b. Aplicaciones instaladas (Configuracion de Windows -> Aplicaciones -> Aplicaciones instaladas)
    $uninstallKeyPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$RunValueName"
    New-Item -Path $uninstallKeyPath -Force | Out-Null
    Set-ItemProperty -Path $uninstallKeyPath -Name "DisplayName" -Value $AppDisplayName -Type String
    Set-ItemProperty -Path $uninstallKeyPath -Name "DisplayVersion" -Value $AppVersion -Type String
    Set-ItemProperty -Path $uninstallKeyPath -Name "Publisher" -Value $AppPublisher -Type String
    Set-ItemProperty -Path $uninstallKeyPath -Name "InstallLocation" -Value $appDir -Type String
    Set-ItemProperty -Path $uninstallKeyPath -Name "UninstallString" -Value "cmd.exe /c `"$appDir\desinstalar.bat`"" -Type String
    Set-ItemProperty -Path $uninstallKeyPath -Name "QuietUninstallString" -Value "cmd.exe /c `"$appDir\desinstalar.bat`" /S" -Type String
    Set-ItemProperty -Path $uninstallKeyPath -Name "NoModify" -Value 1 -Type DWord
    Set-ItemProperty -Path $uninstallKeyPath -Name "NoRepair" -Value 1 -Type DWord
    if ($iconLoc) {
        Set-ItemProperty -Path $uninstallKeyPath -Name "DisplayIcon" -Value $iconLoc -Type String
    }
    $sizeBytes = 0
    try {
        $sizeBytes = (Get-ChildItem -Path $appDir -Recurse -File -ErrorAction SilentlyContinue | Measure-Object -Property Length -Sum).Sum
    }
    catch {
    }
    $sizeKb = [int][Math]::Max(1, [Math]::Round($sizeBytes / 1024))
    Set-ItemProperty -Path $uninstallKeyPath -Name "EstimatedSize" -Value $sizeKb -Type DWord
    Write-Output "Registro de Aplicaciones instaladas actualizado ($AppPublisher, v$AppVersion)."

    # 3c. App Paths (permite ejecutar 'MarkdownToHTML.exe' desde Win+R)
    if ($launcherExe) {
        $appPathsKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\App Paths\$LauncherName"
        New-Item -Path $appPathsKey -Force | Out-Null
        Set-ItemProperty -Path $appPathsKey -Name "(Default)" -Value $launcherExe -Type String
        Set-ItemProperty -Path $appPathsKey -Name "Path" -Value $appDir -Type String
        Write-Output "App Paths registrado para $LauncherName."

        # 3d. Migrar entrada existente de inicio automatico (pythonw.exe -> MarkdownToHTML.exe --tray)
        $runKeyPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
        if (Test-Path $runKeyPath) {
            $existingRun = (Get-ItemProperty -Path $runKeyPath -Name $RunValueName -ErrorAction SilentlyContinue).$RunValueName
            if ($existingRun) {
                $newRunCmd = "`"$launcherExe`" --tray"
                Set-ItemProperty -Path $runKeyPath -Name $RunValueName -Value $newRunCmd -Type String
                Write-Output "Inicio automatico migrado a ejecutable nativo: $newRunCmd"
            }
        }
    }

    try {
        Ensure-ShellHelpers
        [Md2HtmlShellHelper]::NotifyShellChanged()
    }
    catch {
    }
}
