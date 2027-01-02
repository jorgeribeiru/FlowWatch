# Execução local independente da API. O agendamento é opcional e externo.
[CmdletBinding()]
param(
    [string]$Database,
    [switch]$Preview,
    [switch]$RecheckKnown
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Execute uv sync --locked na raiz do projeto antes de agendar.'
}
if (-not $Database) {
    $Database = Join-Path $root '.local\integral.duckdb'
}
if ($Database -notmatch '^(?:[A-Za-z]:[\\/]|\\\\[^\\]+\\[^\\]+\\)') {
    throw 'Use um caminho absoluto para o banco.'
}
$logDir = Join-Path $root '.local\logs'
[void][System.IO.Directory]::CreateDirectory($logDir)
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$log = Join-Path $logDir "sync-$stamp-$PID.log"
$arguments = @('-X', 'utf8', '-c', 'from flowwatch.cli import main; raise SystemExit(main())', 'sync', '--db', $Database)
if ($Preview) { $arguments += '--preview' }
if ($RecheckKnown) { $arguments += '--recheck-known' }

$env:PYTHONIOENCODING = 'utf-8'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
"Inicio $(Get-Date -Format o) | $Database" | Out-File -FilePath $log -Encoding utf8
try {
    # A CLI registra a cobertura em stdout mesmo com falha parcial (código 2).
    $ErrorActionPreference = 'Continue'
    & $python @arguments 2>&1 | Out-File -FilePath $log -Encoding utf8 -Append
    $code = $LASTEXITCODE
} finally {
    "Fim $(Get-Date -Format o) | codigo $code" | Out-File -FilePath $log -Encoding utf8 -Append
    Write-Output $log
}
exit $code
