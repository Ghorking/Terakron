param(
    [string]$Origem,
    [string]$PastaLocal=(Join-Path $env:LOCALAPPDATA 'TeraKron\Cancelamentos\Beta-publica')
)
$ErrorActionPreference = 'Stop'
if (-not $Origem) {
    if (-not $env:OneDrive) {
        throw 'OneDrive não está configurado nesta sessão. Informe a pasta sincronizada em -Origem.'
    }
    $Origem = Join-Path $env:OneDrive 'TeraKron\Cancelamentos\Beta-publica'
}
if (-not (Test-Path -LiteralPath $Origem -PathType Container)) {
    throw 'A pasta de origem do registro não está disponível. Confira a sincronização do OneDrive.'
}
$falhas = 0
foreach ($file in Get-ChildItem -LiteralPath $Origem -File -Filter '*.json') {
    if ($file.BaseName -cnotmatch '^[0-9a-f]{64}$') { continue }
    try {
        & "$PSScriptRoot/guardar-registro-local.ps1" -Arquivo $file.FullName -HashEsperado $file.BaseName -PastaLocal $PastaLocal
    } catch {
        $falhas++
    }
}
if ($falhas) { throw "$falhas cópia(s) do registro ficaram pendentes de sincronização ou conferência." }
