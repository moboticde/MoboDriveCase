[CmdletBinding()]
param(
    [string]$Name = "ConfigLoader",
    [switch]$SkipClean
)

$ErrorActionPreference = "Stop"
$projectRoot = $PSScriptRoot
Push-Location $projectRoot
try {
    $entryPoint = "02_EOL_files\\flash_config\\FlashConfig.py"
    if (-not (Test-Path $entryPoint)) {
        throw "Entry-point script not found at $entryPoint"
    }

    $resourceDir = Join-Path $projectRoot "02_EOL_files\resources"
    $iconPath    = Join-Path $projectRoot "02_EOL_files\icons\ConfigLoader.ico"
    $pyInstallerArgs = @(
        "--onefile",
        "--noconfirm",
        "--name", $Name,
        "--paths", "02_EOL_files",
        "--hidden-import", "can.interfaces.gs_usb",
        "--hidden-import", "can.interfaces.slcan",
        "--collect-submodules", "gs_usb"
    )

    if (-not $SkipClean) {
        $pyInstallerArgs = @("--clean") + $pyInstallerArgs
    }

    if (Test-Path $resourceDir) {
        $pyInstallerArgs += @("--add-data", "$resourceDir;resources")
    } else {
        Write-Warning "resources folder missing at $resourceDir. Embedded configs/DLLs will be skipped."
    }

    if (Test-Path $iconPath) {
        $pyInstallerArgs += @("--icon", $iconPath)
    } else {
        Write-Warning "Icon not found at $iconPath. Using default PyInstaller icon."
    }

    python -m PyInstaller --version > $null 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller is not installed for the active interpreter. Install it via 'python -m pip install pyinstaller'."
    }

    Write-Host "[INFO] Running PyInstaller with args: $($pyInstallerArgs -join ' ')"
    python -m PyInstaller @pyInstallerArgs $entryPoint
}
finally {
    Pop-Location
}
