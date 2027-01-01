Add-Type -AssemblyName Microsoft.VisualBasic
$deviceIp = [Microsoft.VisualBasic.Interaction]::InputBox("Enter your Times Gate II Wi-Fi IPv4 address from the app or router. Cancel if unknown.", "Divoom LAN setup")
if (!$deviceIp) { exit 1 }
if ($deviceIp -notmatch '^192\.168\.1\.\d{1,3}$' -or ![ipaddress]::TryParse($deviceIp,[ref]$null)) { throw 'Expected a local 192.168.1.x address' }
$folder = Join-Path $env:LOCALAPPDATA DivoomLAN
New-Item -ItemType Directory -Force -Path $folder | Out-Null
Set-Content -Path "$folder\host.txt" -Value $deviceIp -Encoding ascii
$secret = Get-Credential -UserName $deviceIp -Message "Enter Divoom LocalToken in the password field. Windows protects it for your account. Cancel to save IP only."
if ($secret -and $secret.UserName -eq $deviceIp) {
    $secret | Export-Clixml -Path "$folder\timegate.xml"
}
