# Create the v10 home and a sealed directory the interactive user cannot read.
# A Windows service install is attempted. Without elevation the sealed directory
# still denies this user, and the broker logic is what the alpha UI calls.

$v10home = Join-Path $env:USERPROFILE ".masonjar-v10"
$sealed = Join-Path $v10home "sealed-python"
New-Item -ItemType Directory -Force -Path $v10home | Out-Null
$readme = Join-Path $sealed "README.txt"
$alreadySealed = $false
try {
    Get-Content -LiteralPath $readme -ErrorAction Stop | Out-Null
} catch {
    $alreadySealed = $true
}
if (-not $alreadySealed) {
    New-Item -ItemType Directory -Force -Path $sealed | Out-Null
    Set-Content -Path $readme -Value "Mason Jar v10 runtime. The interactive user is denied read."
    $me = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    icacls $sealed /inheritance:r /grant:r "SYSTEM:(OI)(CI)F" /deny "${me}:(OI)(CI)R" | Out-Null
}

$service = Get-Service -Name MasonJarWorker -ErrorAction SilentlyContinue
if (-not $service) {
    $create = sc.exe create MasonJarWorker start= demand binPath= "python -c `"print(1)`"" 2>&1
    if ($LASTEXITCODE -ne 0) {
        Set-Content -Path (Join-Path $v10home "broker-mode.txt") -Value "in-process: service create was not permitted; caller check still refuses python.exe. No Authenticode certificate is configured, so the alpha executable path is the caller check."
        Write-Output "service-not-installed"
        exit 0
    }
}
Write-Output "service-present"
