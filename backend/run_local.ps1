$ErrorActionPreference = 'Stop'
$envFile = Join-Path $PSScriptRoot '.env'

if (-not (Test-Path -LiteralPath $envFile)) {
    $secretBytes = New-Object byte[] 32
    $generator = [Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $generator.GetBytes($secretBytes)
    }
    finally {
        $generator.Dispose()
    }
    $secret = [Convert]::ToBase64String($secretBytes)
    @("JWT_SECRET_KEY=$secret", 'COOKIE_SECURE=false') | Set-Content -LiteralPath $envFile -Encoding ASCII
    Write-Host 'Created backend/.env with a random local JWT secret.'
}

foreach ($line in Get-Content -LiteralPath $envFile) {
    if ($line -match '^\s*(#|$)') { continue }
    $parts = $line -split '=', 2
    if ($parts.Count -ne 2) { throw "Invalid setting in $envFile" }
    [Environment]::SetEnvironmentVariable($parts[0].Trim(), $parts[1].Trim(), 'Process')
}

if ([string]::IsNullOrWhiteSpace($env:JWT_SECRET_KEY) -or $env:JWT_SECRET_KEY.Length -lt 32) {
    throw 'backend/.env must contain a JWT_SECRET_KEY with at least 32 characters.'
}

Push-Location $PSScriptRoot
try {
    python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
}
finally {
    Pop-Location
}
