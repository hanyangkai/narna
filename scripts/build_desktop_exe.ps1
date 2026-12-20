#Requires -Version 5.1
# Build portable NARNA-Desktop Windows folder (PyInstaller)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path (Join-Path $Root "pyproject.toml"))) {
  $Root = Split-Path -Parent $PSScriptRoot
}
Set-Location $Root

Write-Host "==> install build deps" -ForegroundColor Cyan
python -m pip install -q -e ".[desktop,app]" pyinstaller

Write-Host "==> pyinstaller" -ForegroundColor Cyan
Push-Location desktop
python -m PyInstaller --noconfirm --clean narna-desktop.spec
Pop-Location

$out = Join-Path $Root "desktop\dist\NARNA-Desktop"
if (-not (Test-Path (Join-Path $out "NARNA.exe"))) {
  Write-Host "Build failed — exe missing at $out" -ForegroundColor Red
  exit 1
}

if ($env:NARNA_WINDOWS_CERT) {
  Write-Host "==> sign NARNA.exe" -ForegroundColor Cyan
  $signtool = Get-Command signtool.exe -ErrorAction SilentlyContinue
  if (-not $signtool) { throw "signtool.exe is required when NARNA_WINDOWS_CERT is set" }
  & signtool.exe sign /fd SHA256 /a /f $env:NARNA_WINDOWS_CERT /p $env:NARNA_WINDOWS_CERT_PASSWORD (Join-Path $out "NARNA.exe")
} else {
  Write-Host "NARNA.exe is unsigned because NARNA_WINDOWS_CERT is unset." -ForegroundColor Yellow
}

Copy-Item (Join-Path $Root "desktop\README.md") (Join-Path $out "README.md") -Force
@"
NARNA cho Windows (portable, không cần cài Python)

1. Giải nén cả thư mục NARNA-Desktop (đừng chạy thẳng trong file zip).
2. Bấm đúp NARNA.exe. NARNA mở trong cửa sổ riêng; đóng cửa sổ sẽ thu vào khay hệ thống (Open/Quit từ icon khay).
   Nếu Windows SmartScreen hiện "Windows protected your PC": More info → Run anyway.
3. Dán key OpenRouter / OpenAI / Ollama (lưu trong %USERPROFILE%\.narna).

Muốn ghim: chuột phải NARNA.exe → Pin to Start, hoặc Send to → Desktop (create shortcut).
Log: %USERPROFILE%\.narna\desktop.log
"@ | Set-Content -Encoding utf8 (Join-Path $out "START-HERE.txt")

$zipDir = Join-Path $Root "dist"
New-Item -ItemType Directory -Force -Path $zipDir | Out-Null
$zip = Join-Path $zipDir "NARNA-Desktop-windows.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path $out -DestinationPath $zip -Force
Write-Host "OK: $zip" -ForegroundColor Green
Write-Host "Run: $out\NARNA.exe"
