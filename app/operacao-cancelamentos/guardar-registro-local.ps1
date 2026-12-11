param(
    [string]$Arquivo,
    [string]$PastaLocal=(Join-Path $env:LOCALAPPDATA 'TeraKron\Cancelamentos\Beta-publica'),
    [string]$HashEsperado
)
$ErrorActionPreference = 'Stop'
function Get-RegistroSHA256([byte[]]$Bytes) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        return [BitConverter]::ToString($sha.ComputeHash($Bytes)).Replace('-','')
    } finally {
        $sha.Dispose()
    }
}
$pasta = $PastaLocal
[void][IO.Directory]::CreateDirectory($pasta)
if (-not $Arquivo) {
    Write-Output $pasta
    return
}
# Recebe a exportação assinada por um canal autenticado. A conferência
# criptográfica usa a chave da beta no procedimento de retorno.
$origem = (Resolve-Path -LiteralPath $Arquivo).Path
$codificacao = [Text.UTF8Encoding]::new($false,$true)
if ($HashEsperado) {
    $dados = [IO.File]::ReadAllBytes($origem)
    $hash = Get-RegistroSHA256 $dados
    if ($hash -ine $HashEsperado) { throw 'Cópia divergente do nome SHA-256.' }
    $texto = $codificacao.GetString($dados).TrimStart([char]0xFEFF)
} else {
    $texto = [IO.File]::ReadAllText($origem)
    $dados = $codificacao.GetBytes($texto)
}
$recibo = ConvertFrom-Json -InputObject $texto
if ($recibo -isnot [pscustomobject] -or
    ($recibo.version -isnot [int] -and $recibo.version -isnot [long]) -or $recibo.version -ne 1 -or
    $recibo.signature -isnot [string] -or $recibo.signature -cnotmatch '^[a-f0-9]{64}$' -or
    $recibo.entries -isnot [array]) {
    throw 'Selecione uma exportação do registro de cancelamentos.'
}
foreach ($item in $recibo.entries) {
    if ($item -isnot [string] -or $item -cnotmatch '^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}(\.[a-f0-9]{64})?$') {
        throw 'A exportação contém um identificador inválido.'
    }
}
$destino = Join-Path $pasta ($recibo.signature + '.json')
$temporario = Join-Path $pasta ([guid]::NewGuid().ToString() + '.tmp')
try {
    [IO.File]::WriteAllBytes($temporario,$dados)
    try {
        [IO.File]::Move($temporario,$destino)
    } catch [IO.IOException] {
        if (-not [IO.File]::Exists($destino)) { throw }
        if ((Get-RegistroSHA256 ([IO.File]::ReadAllBytes($destino))) -ne (Get-RegistroSHA256 $dados)) {
            throw 'Já existe um arquivo diferente com esta assinatura.'
        }
    }
} finally {
    if ([IO.File]::Exists($temporario)) { [IO.File]::Delete($temporario) }
}
Write-Output $destino
