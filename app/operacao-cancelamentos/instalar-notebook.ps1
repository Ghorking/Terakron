param([string]$Origem)

$ErrorActionPreference='Stop'
if ($Origem) {
    $pasta = Get-Item -LiteralPath $Origem -ErrorAction Stop
    if ($pasta -isnot [IO.DirectoryInfo]) { throw '-Origem deve indicar uma pasta sincronizada do OneDrive.' }
    $Origem = $pasta.FullName
    if ($Origem.EndsWith('\')) { $Origem += '.' }
}
$dir=Join-Path $env:LOCALAPPDATA 'TeraKron\Sincronizador'
[void][IO.Directory]::CreateDirectory($dir)
foreach ($name in 'guardar-registro-local.ps1','receber.ps1') {Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination $dir -Force}
$powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$receiver = Join-Path $dir 'receber.ps1'
$arguments = '-NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File "'+$receiver+'"'
if ($Origem) { $arguments += ' -Origem "'+$Origem+'"' }
$action = New-ScheduledTaskAction -Execute $powershell -Argument $arguments
$user=[Security.Principal.WindowsIdentity]::GetCurrent().Name
$login=New-ScheduledTaskTrigger -AtLogOn -User $user
$retry=New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 15)
$settings=New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName 'TeraKron - receber cancelamentos' -Action $action -Trigger @($login,$retry) -User $user -Settings $settings -Force
