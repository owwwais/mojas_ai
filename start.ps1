$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
python bot.py run
exit $LASTEXITCODE
