param(
    [switch]$WithObservability
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example."
}

if ($WithObservability) {
    docker compose -f compose.yaml -f compose.observability.yaml up --build -d
} else {
    docker compose up --build -d
}

Write-Host "PulseGuard started:"
Write-Host "  Dashboard:   http://localhost:3000"
Write-Host "  API Docs:    http://localhost:8000/docs"
Write-Host "  Demo Target: http://localhost:8090"
