# Called by start-windows.bat: downloads the newest Clip Factory from GitHub.
$ErrorActionPreference = "Stop"
$repo = "bigclipper55-max/Clip-Factory"
$app = Split-Path -Parent $MyInvocation.MyCommand.Path
$headers = @{ "Accept" = "application/vnd.github.sha"; "User-Agent" = "ClipFactory" }
$tokenFile = Join-Path $env:USERPROFILE "ClipFactoryData\github_token.txt"
if (Test-Path $tokenFile) { $headers["Authorization"] = "Bearer " + (Get-Content $tokenFile -Raw).Trim() }
try {
  $latest = (Invoke-WebRequest -UseBasicParsing -Headers $headers "https://api.github.com/repos/$repo/commits/main").Content.Trim()
} catch { Write-Host "(Couldn't check for updates, starting the version you have.)"; exit 0 }
$verFile = Join-Path $app ".version"
if ((Test-Path $verFile) -and ((Get-Content $verFile -Raw).Trim() -eq $latest)) { Write-Host "Clip Factory is up to date."; exit 0 }
Write-Host "Downloading the newest version of Clip Factory..."
$tmp = Join-Path $env:TEMP ("clipfactory-" + [guid]::NewGuid())
New-Item -ItemType Directory $tmp | Out-Null
$headers.Remove("Accept")
try {
  Invoke-WebRequest -UseBasicParsing -Headers $headers -OutFile "$tmp\app.zip" "https://api.github.com/repos/$repo/zipball/main"
  Expand-Archive "$tmp\app.zip" "$tmp\x"
  $src = (Get-ChildItem "$tmp\x" -Directory | Select-Object -First 1).FullName
  Copy-Item "$src\*" $app -Recurse -Force
  Set-Content $verFile $latest
  Write-Host "Updated!"
  exit 3
} catch { Write-Host "(Update failed, starting the version you have.)"; exit 0 }
finally { Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue }
