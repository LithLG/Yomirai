[CmdletBinding()]
param(
    [string]$InstallerPath = (Join-Path $PSScriptRoot "..\dist\Yomirai-Setup-windows-x64.exe"),
    [string]$PreviousInstallerPath = "",
    [int]$StartupTimeoutSeconds = 20,
    [int]$InstallerTimeoutSeconds = 180
)

$ErrorActionPreference = "Stop"

. (Join-Path $PSScriptRoot "test_process_helpers.ps1")
$installer = (Resolve-Path -LiteralPath $InstallerPath).Path
$previousInstaller = $null
if ($PreviousInstallerPath) {
    $previousInstaller = (Resolve-Path -LiteralPath $PreviousInstallerPath).Path
}
$uninstallRegistryPaths = @(
    "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{8D36A480-7D6A-4A3C-A7E2-CAADBAA8E8A6}_is1",
    "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{8D36A480-7D6A-4A3C-A7E2-CAADBAA8E8A6}_is1",
    "HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\{8D36A480-7D6A-4A3C-A7E2-CAADBAA8E8A6}_is1"
)
$existingInstall = $uninstallRegistryPaths | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if ($existingInstall) {
    throw "O teste foi interrompido para proteger uma instalação já registrada: $existingInstall"
}
$buildRoot = Join-Path $PSScriptRoot "..\build"
New-Item -ItemType Directory -Path $buildRoot -Force | Out-Null
$buildRoot = (Resolve-Path -LiteralPath $buildRoot).Path
$tempRoot = Join-Path $buildRoot ("installer-test-" + [guid]::NewGuid().ToString("N"))
$profileRoot = Join-Path $tempRoot "profile"
$installRoot = Join-Path $tempRoot "installed"
$installLog = Join-Path $tempRoot "install.log"
$appExecutable = Join-Path $installRoot "Yomirai.exe"
$uninstaller = Join-Path $installRoot "unins000.exe"
$startMenuShortcut = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Yomirai.lnk"
$shortcutBackup = Join-Path $tempRoot "existing-start-menu-shortcut.lnk"
$hadStartMenuShortcut = Test-Path -LiteralPath $startMenuShortcut -PathType Leaf
$appProcess = $null
$installerProcess = $null
$uninstallerProcess = $null

function Wait-ForProcess {
    param(
        [Parameter(Mandatory)] [System.Diagnostics.Process]$Process,
        [Parameter(Mandatory)] [int]$TimeoutSeconds,
        [Parameter(Mandatory)] [string]$Description
    )
    if (-not $Process.WaitForExit($TimeoutSeconds * 1000)) {
        Stop-Process -Id $Process.Id -Force -ErrorAction SilentlyContinue
        throw "$Description excedeu o tempo limite de $TimeoutSeconds segundos."
    }
    if ($Process.ExitCode -ne 0) {
        throw "$Description terminou com código $($Process.ExitCode)."
    }
}

try {
    New-Item -ItemType Directory -Path (Join-Path $profileRoot "AppData\Roaming") -Force | Out-Null
    New-Item -ItemType Directory -Path (Join-Path $profileRoot "AppData\Local") -Force | Out-Null
    if ($hadStartMenuShortcut) {
        Copy-Item -LiteralPath $startMenuShortcut -Destination $shortcutBackup -Force
    }

    $installerArguments = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /NOCANCEL /NOICONS /DIR=`"$installRoot`" /LOG=`"$installLog`""
    if ($previousInstaller) {
        $previousLog = Join-Path $tempRoot "install-previous.log"
        $previousArguments = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /NOCANCEL /NOICONS /DIR=`"$installRoot`" /LOG=`"$previousLog`""
        $installerProcess = Start-Process -FilePath $previousInstaller -ArgumentList $previousArguments -PassThru -WindowStyle Hidden
        Wait-ForProcess -Process $installerProcess -TimeoutSeconds $InstallerTimeoutSeconds -Description "Instalador da versão anterior"
        $installerProcess = $null
    }

    $installerProcess = Start-Process -FilePath $installer -ArgumentList $installerArguments -PassThru -WindowStyle Hidden
    Wait-ForProcess -Process $installerProcess -TimeoutSeconds $InstallerTimeoutSeconds -Description "Instalador"

    foreach ($requiredFile in @(
        $appExecutable,
        (Join-Path $installRoot "LICENSE"),
        (Join-Path $installRoot "THIRD_PARTY_NOTICES.md"),
        (Join-Path $installRoot "THIRD_PARTY_LICENSES\Qt-LGPL-3.0.txt"),
        (Join-Path $installRoot "THIRD_PARTY_LICENSES\Inno-Setup-License.txt"),
        (Join-Path $installRoot "THIRD_PARTY_LICENSES\Lucide-ISC.txt"),
        (Join-Path $installRoot "THIRD_PARTY_LICENSES\Feather-MIT.txt"),
        $uninstaller
    )) {
        if (-not (Test-Path -LiteralPath $requiredFile -PathType Leaf)) {
            throw "O instalador não criou o arquivo esperado: $requiredFile"
        }
    }

    $appProcess = Start-IsolatedProcess -FilePath $appExecutable -WorkingDirectory $installRoot -Environment @{
        USERPROFILE = $profileRoot
        HOME = $profileRoot
        APPDATA = Join-Path $profileRoot "AppData\Roaming"
        LOCALAPPDATA = Join-Path $profileRoot "AppData\Local"
        QT_QPA_PLATFORM = "offscreen"
    }
    if ($appProcess.WaitForExit($StartupTimeoutSeconds * 1000)) {
        throw "O aplicativo instalado fechou durante a inicialização (código $($appProcess.ExitCode))."
    }
    Stop-Process -Id $appProcess.Id -Force -ErrorAction SilentlyContinue
    $appProcess.WaitForExit(5000) | Out-Null
    $appProcess.Close()
    $appProcess = $null

    $uninstallerProcess = Start-Process -FilePath $uninstaller -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART" -PassThru -WindowStyle Hidden
    Wait-ForProcess -Process $uninstallerProcess -TimeoutSeconds $InstallerTimeoutSeconds -Description "Desinstalador"
    if (Test-Path -LiteralPath $appExecutable) {
        throw "A desinstalação terminou, mas Yomirai.exe ainda está instalado."
    }
    foreach ($userFile in @(
        (Join-Path $profileRoot ".yomirai\config.json"),
        (Join-Path $profileRoot ".yomirai\history.db")
    )) {
        if (-not (Test-Path -LiteralPath $userFile -PathType Leaf)) {
            throw "A desinstalação removeu ou não preservou os dados do usuário: $userFile"
        }
    }
    if ($hadStartMenuShortcut) {
        Copy-Item -LiteralPath $shortcutBackup -Destination $startMenuShortcut -Force
    } elseif (Test-Path -LiteralPath $startMenuShortcut) {
        Remove-Item -LiteralPath $startMenuShortcut -Force
    }

    Write-Output "Instalação silenciosa concluída em uma pasta isolada."
    if ($previousInstaller) {
        Write-Output "Atualização sobre a instalação anterior concluída no mesmo diretório."
    }
    Write-Output "O aplicativo instalado permaneceu aberto por $StartupTimeoutSeconds segundos."
    Write-Output "Desinstalação silenciosa concluída e os arquivos do aplicativo foram removidos."
    Write-Output "Configuração e cache fora da pasta do app foram preservados pela desinstalação."
} finally {
    if ($appProcess -and -not $appProcess.HasExited) {
        Stop-Process -Id $appProcess.Id -Force -ErrorAction SilentlyContinue
    }
    if (Test-Path -LiteralPath $uninstaller -PathType Leaf) {
        $cleanupProcess = Start-Process -FilePath $uninstaller -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART" -PassThru -WindowStyle Hidden
        if (-not $cleanupProcess.WaitForExit($InstallerTimeoutSeconds * 1000)) {
            Stop-Process -Id $cleanupProcess.Id -Force -ErrorAction SilentlyContinue
        }
    }
    if ($hadStartMenuShortcut -and (Test-Path -LiteralPath $shortcutBackup -PathType Leaf)) {
        Copy-Item -LiteralPath $shortcutBackup -Destination $startMenuShortcut -Force
    } elseif (-not $hadStartMenuShortcut -and (Test-Path -LiteralPath $startMenuShortcut -PathType Leaf)) {
        Remove-Item -LiteralPath $startMenuShortcut -Force -ErrorAction SilentlyContinue
    }

    foreach ($process in @($appProcess, $installerProcess, $uninstallerProcess)) {
        if ($process -and -not $process.HasExited) {
            Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
        }
        if ($process) {
            $process.WaitForExit(5000) | Out-Null
            $process.Close()
        }
    }

    $tempFullPath = [System.IO.Path]::GetFullPath($tempRoot)
    $allowedBuildRoot = [System.IO.Path]::GetFullPath($buildRoot).TrimEnd("\") + "\"
    if ($tempFullPath.StartsWith($allowedBuildRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
        Remove-Item -LiteralPath $tempFullPath -Recurse -Force -ErrorAction SilentlyContinue
    } else {
        throw "O caminho temporário de teste saiu da pasta build; a limpeza foi interrompida."
    }
}
