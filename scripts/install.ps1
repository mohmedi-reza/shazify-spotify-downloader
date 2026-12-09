# Shazify installer (Windows) - safe to pipe: iwr -useb <raw-url> | iex
#
# Design rules (AI agents drive this):
#   - downloads the NSIS setup from GitHub release assets
#   - SHA256-verified against the release's checksums.txt before install
#   - runs the setup silently (Program Files + Start Menu + desktop shortcut)
$ErrorActionPreference = "Stop"

$repo = "mohmedi-reza/shazify-spotify-downloader"
$base = "https://github.com/$repo/releases/latest/download"
$asset = "Shazify-Setup.exe"

Write-Host "downloading $asset (latest release)..."
$tmp = Join-Path $env:TEMP "shazify-install-$PID"
New-Item -ItemType Directory -Force -Path $tmp | Out-Null
try {
    Invoke-WebRequest -UseBasicParsing -Uri "$base/$asset" -OutFile (Join-Path $tmp $asset)
    Invoke-WebRequest -UseBasicParsing -Uri "$base/checksums.txt" -OutFile (Join-Path $tmp "checksums.txt")

    $expectedLine = Select-String -Path (Join-Path $tmp "checksums.txt") -Pattern ([regex]::Escape($asset) + "$") | Select-Object -First 1
    if (-not $expectedLine) { throw "checksums.txt has no entry for $asset" }
    $expected = ($expectedLine.Line -split "\s+")[0].ToLower()
    $actual = (Get-FileHash -Algorithm SHA256 (Join-Path $tmp $asset)).Hash.ToLower()
    if ($actual -ne $expected) { throw "SHA256 mismatch for $asset (got $actual, want $expected)" }
    Write-Host "checksum verified"

    $setup = Join-Path $tmp $asset
    Write-Host "running installer (UAC prompt may appear)..."
    $p = Start-Process -FilePath $setup -ArgumentList "/S" -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "installer exited with code $($p.ExitCode)" }
}
finally {
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
}

Write-Host ""
Write-Host "installed: Shazify (Start Menu + Desktop)"
Write-Host "CLI binary: C:\Program Files\Shazify\shazify.exe"
Write-Host "try: & 'C:\Program Files\Shazify\shazify.exe' --help"
