$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$Python = if ($env:PYTHON) { $env:PYTHON } else { "python" }
$BuildVenv = if ($env:BUILD_VENV) { $env:BUILD_VENV } else { ".build-venv" }
$AppName = if ($env:APP_NAME) { $env:APP_NAME } else { "YoudaoNotePull" }

$VenvPython = [System.IO.Path]::GetFullPath((Join-Path $BuildVenv "Scripts\python.exe"))
$PyInstaller = [System.IO.Path]::GetFullPath((Join-Path $BuildVenv "Scripts\pyinstaller.exe"))

if (-not (Test-Path $PyInstaller)) {
    Write-Host "[build] Creating build environment: $BuildVenv"
    & $Python -m venv $BuildVenv
    if ($LASTEXITCODE -ne 0) { throw "Failed to create build environment" }
    & $VenvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw "Failed to upgrade pip" }
    & $VenvPython -m pip install -r requirements.txt pyinstaller
    if ($LASTEXITCODE -ne 0) { throw "Failed to install build dependencies" }
}

if (Test-Path build) { Remove-Item -Recurse -Force build }
if (Test-Path dist) { Remove-Item -Recurse -Force dist }
if (Test-Path "$AppName.spec") { Remove-Item -Force "$AppName.spec" }

& $PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --name $AppName `
    --paths . `
    --add-data "webui/static;webui/static" `
    --hidden-import markdownify `
    webui/entry.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed" }

$DistDir = Join-Path "dist" $AppName
$ExePath = Join-Path $DistDir "$AppName.exe"
if (-not (Test-Path $ExePath)) {
    throw "Build failed: $ExePath not found"
}

$Arch = (& $VenvPython -c "import platform; print(platform.machine())").Trim().ToLowerInvariant()
if ($LASTEXITCODE -ne 0) { throw "Failed to detect architecture" }
if ($Arch -eq "amd64") { $Arch = "x64" }
$ZipPath = Join-Path "dist" "$AppName-Windows-$Arch.zip"
Compress-Archive -Path $DistDir -DestinationPath $ZipPath -Force

Write-Host "[build] App directory: $DistDir"
Write-Host "[build] Executable: $ExePath"
Write-Host "[build] Archive: $ZipPath"
