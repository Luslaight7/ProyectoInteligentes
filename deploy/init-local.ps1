# Genera solo configuración local. No muestra secretos ni reemplaza un .env existente.
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$localEnvPath = Join-Path $projectRoot '.env'
if (Test-Path -LiteralPath $localEnvPath) {
    Write-Output '.env ya existe; se conserva sin cambios.'
    exit 0
}
function New-LocalSecret {
    $secretBytes = New-Object byte[] 32
    $generator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $generator.GetBytes($secretBytes) } finally { $generator.Dispose() }
    return ([System.BitConverter]::ToString($secretBytes)).Replace('-', '').ToLowerInvariant()
}
$template = [System.IO.File]::ReadAllText((Join-Path $projectRoot '.env.example'))
$template = $template.Replace('CHANGE_ME_GENERATE_LOCALLY', 'PLACEHOLDER')
$template = $template.Replace('POSTGRES_PASSWORD=PLACEHOLDER', ('POSTGRES_PASSWORD=' + (New-LocalSecret)))
$template = $template.Replace('JWT_SECRET=PLACEHOLDER', ('JWT_SECRET=' + (New-LocalSecret)))
$envBytes = [System.Text.UTF8Encoding]::new($false).GetBytes($template)
# CreateNew protege también frente a dos ejecuciones simultáneas.
$envStream = [System.IO.File]::Open($localEnvPath, [System.IO.FileMode]::CreateNew)
try { $envStream.Write($envBytes, 0, $envBytes.Length) } finally { $envStream.Dispose() }
Write-Output '.env generado con secretos aleatorios. No compartir ni versionar este archivo.'
