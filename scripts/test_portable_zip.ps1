[CmdletBinding()]
param(
    [string]$ArchivePath = (Join-Path $PSScriptRoot "..\dist\Yomirai-portable-windows-x64.zip"),
    [int]$StartupTimeoutSeconds = 20
)

$ErrorActionPreference = "Stop"

. (Join-Path $PSScriptRoot "test_process_helpers.ps1")

Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = (Resolve-Path -LiteralPath $ArchivePath).Path
$zip = [System.IO.Compression.ZipFile]::OpenRead($archive)
try {
    $entries = @($zip.Entries | ForEach-Object { $_.FullName.Replace("\", "/") })
} finally {
    $zip.Dispose()
}

if ($entries -notcontains "Yomirai/Yomirai.exe") {
    throw "O ZIP não contém Yomirai/Yomirai.exe."
}
if ($entries -notcontains "Yomirai/LICENSE") {
    throw "O ZIP não contém a licença MIT exigida para redistribuição."
}
if ($entries -notcontains "Yomirai/THIRD_PARTY_NOTICES.md") {
    throw "O ZIP não contém o índice de licenças de terceiros."
}
foreach ($requiredLicense in @(
    "Yomirai/THIRD_PARTY_LICENSES/MANIFEST.txt",
    "Yomirai/THIRD_PARTY_LICENSES/Qt-LGPL-3.0.txt",
    "Yomirai/THIRD_PARTY_LICENSES/Inno-Setup-License.txt",
    "Yomirai/THIRD_PARTY_LICENSES/Lucide-ISC.txt",
    "Yomirai/THIRD_PARTY_LICENSES/Feather-MIT.txt"
)) {
    if ($entries -notcontains $requiredLicense) {
        throw "O ZIP não contém o aviso de licença esperado: $requiredLicense"
    }
}
if (-not ($entries | Where-Object { $_ -match "rapidocr-[^/]+\.dist-info/licenses/MODEL_LICENSES\.md$" })) {
    throw "O ZIP não preserva o aviso de licença dos modelos RapidOCR incluídos."
}
foreach ($requiredAsset in @(
    "Yomirai/_internal/Yomirai_Identity/Yomirai.ico",
    "Yomirai/_internal/Yomirai_Identity/Yomirai_Icon_512.png",
    "Yomirai/_internal/assets/icons/lucide/chevron-down.svg",
    "Yomirai/_internal/assets/icons/lucide/lock-keyhole.svg",
    "Yomirai/_internal/assets/icons/lucide/mouse-pointer.svg",
    "Yomirai/_internal/assets/icons/lucide/select-chevron-down.svg"
)) {
    if ($entries -notcontains $requiredAsset) {
        throw "O ZIP não contém o arquivo de runtime esperado: $requiredAsset"
    }
}
$iconAssets = @($entries | Where-Object { $_ -match '^Yomirai/_internal/assets/icons/lucide/[^/]+\.svg$' })
if ($iconAssets.Count -ne 20) {
    throw "Esperados 20 ícones Lucide no bundle; encontrados $($iconAssets.Count)."
}

$forbiddenPatterns = @(
    "(^|/)(tests|docs|\.git|\.venv|__pycache__|build|dist)(/|$)",
    "(^|/)\.env($|\.)",
    "(^|/)(README\.md|CONTRIBUTING\.md|AGENTS\.md)$",
    "^Yomirai/THIRD_PARTY_LICENSES/.*\.(py|pyc|pyd)$",
    "\.(argosmodel|argosmodel\.zip|db|sqlite|sqlite3)$",
    "^Yomirai/(?!_internal/).+\.py$"
)
$forbiddenEntries = @(
    foreach ($entry in $entries) {
        foreach ($pattern in $forbiddenPatterns) {
            if ($entry -match $pattern) {
                $entry
                break
            }
        }
    }
) | Sort-Object -Unique
if ($forbiddenEntries.Count -gt 0) {
    $sample = $forbiddenEntries | Select-Object -First 10
    throw "O ZIP contém $($forbiddenEntries.Count) caminhos de desenvolvimento ou dados locais. Exemplos: $($sample -join ', ')"
}

$buildRoot = Join-Path $PSScriptRoot "..\build"
New-Item -ItemType Directory -Path $buildRoot -Force | Out-Null
$buildRoot = (Resolve-Path -LiteralPath $buildRoot).Path
$tempRoot = Join-Path $buildRoot ("portable-test-" + [guid]::NewGuid().ToString("N"))
$extractRoot = Join-Path $tempRoot "extracted"
$profileRoot = Join-Path $tempRoot "profile"
$bundlePath = Join-Path $extractRoot "Yomirai"
$executable = Join-Path $bundlePath "Yomirai.exe"
$process = $null

try {
    New-Item -ItemType Directory -Path $extractRoot -Force | Out-Null
    New-Item -ItemType Directory -Path (Join-Path $profileRoot "AppData\Roaming") -Force | Out-Null
    New-Item -ItemType Directory -Path (Join-Path $profileRoot "AppData\Local") -Force | Out-Null
    & tar.exe -xf $archive -C $extractRoot
    if ($LASTEXITCODE -ne 0) {
        throw "A extração do ZIP terminou com código $LASTEXITCODE."
    }

    if (-not (Test-Path -LiteralPath $executable -PathType Leaf)) {
        throw "Yomirai.exe não foi encontrado após extrair o ZIP."
    }

    $process = Start-IsolatedProcess -FilePath $executable -WorkingDirectory $extractRoot -Environment @{
        USERPROFILE = $profileRoot
        HOME = $profileRoot
        APPDATA = Join-Path $profileRoot "AppData\Roaming"
        LOCALAPPDATA = Join-Path $profileRoot "AppData\Local"
        QT_QPA_PLATFORM = "offscreen"
    }
    if ($process.WaitForExit($StartupTimeoutSeconds * 1000)) {
        throw "O aplicativo fechou durante a inicialização (código $($process.ExitCode))."
    }

    Write-Output "ZIP válido: conteúdo extraído sem arquivos de desenvolvimento ou dados locais."
    Write-Output "Inicialização do Yomirai permaneceu ativa por $StartupTimeoutSeconds segundos."
} finally {
    if ($process -and -not $process.HasExited) {
        Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
    }
    if ($process) {
        $process.WaitForExit(5000) | Out-Null
        $process.Close()
    }

    $tempFullPath = [System.IO.Path]::GetFullPath($tempRoot)
    $allowedBuildRoot = [System.IO.Path]::GetFullPath($buildRoot).TrimEnd("\") + "\"
    if ($tempFullPath.StartsWith($allowedBuildRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
        Remove-Item -LiteralPath $tempFullPath -Recurse -Force
    } else {
        throw "O caminho temporário de teste saiu da pasta build; a limpeza foi interrompida."
    }
}
