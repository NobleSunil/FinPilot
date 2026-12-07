$ErrorActionPreference = "Stop"
if (-not (Test-Path "tools\tailwindcss.exe")) {
    Write-Error "tools\tailwindcss.exe not found. Download Tailwind CLI v3.4.17 Windows x64 binary into tools\tailwindcss.exe."
}
.\tools\tailwindcss.exe -c tailwind.config.js -i static\src\input.css -o static\css\app.css --minify
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Built minified CSS to static\css\app.css"
