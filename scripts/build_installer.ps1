[CmdletBinding()]
param(
    [string]$CompilerPath = "",
    [string]$AppVersion = "0.1.0"
)

$ErrorActionPreference = "Stop"

if ($env:OS -ne "Windows_NT") {
    throw "O instalador deve ser criado no Windows."
}
if ($AppVersion -notmatch '^\d+\.\d+\.\d+(\.\d+)?$') {
    throw "Use uma versão numérica no formato major.minor.patch, por exemplo 0.1.0."
}

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$bundlePath = Join-Path $repoRoot "dist\Yomirai"
$bundleExecutable = Join-Path $bundlePath "Yomirai.exe"
$bundleLicense = Join-Path $bundlePath "LICENSE"
$scriptPath = Join-Path $repoRoot "Yomirai.iss"
$outputPath = Join-Path $repoRoot "dist\Yomirai-Setup-windows-x64.exe"

foreach ($requiredPath in @($bundleExecutable, $bundleLicense, $scriptPath)) {
    if (-not (Test-Path -LiteralPath $requiredPath -PathType Leaf)) {
        throw "Arquivo necessário não encontrado: $requiredPath. Gere primeiro o bundle com scripts/build_portable.ps1."
    }
}

if (-not $CompilerPath) {
    $compilerCommand = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($compilerCommand) {
        $CompilerPath = $compilerCommand.Source
    } else {
        $knownPaths = @(
            (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
            (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
            (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
            (Join-Path $env:ProgramFiles "Inno Setup 7\ISCC.exe"),
            (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 7\ISCC.exe")
        )
        $CompilerPath = $knownPaths | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
    }
}

if (-not $CompilerPath -or -not (Test-Path -LiteralPath $CompilerPath -PathType Leaf)) {
    throw "ISCC.exe não encontrado. Instale Inno Setup 6/7 ou informe -CompilerPath."
}

$compiler = (Resolve-Path -LiteralPath $CompilerPath).Path
& $compiler "/Qp" "/DMyAppVersion=$AppVersion" $scriptPath
if ($LASTEXITCODE -ne 0) {
    throw "Inno Setup Compiler falhou com código $LASTEXITCODE."
}
if (-not (Test-Path -LiteralPath $outputPath -PathType Leaf)) {
    throw "A compilação terminou sem gerar o instalador esperado: $outputPath"
}

$signature = Get-AuthenticodeSignature -LiteralPath $outputPath
if ($signature.Status -ne "NotSigned") {
    throw "A versão beta foi solicitada sem assinatura digital, mas o estado foi: $($signature.Status)."
}

$size = (Get-Item -LiteralPath $outputPath).Length
Write-Output "Instalador criado: $outputPath"
Write-Output "Versão: $AppVersion"
Write-Output "Assinatura digital: ausente, conforme solicitado."
Write-Output "Tamanho: $([math]::Round($size / 1MB, 1)) MiB"
