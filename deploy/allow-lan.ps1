#Requires -RunAsAdministrator
[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ipaddress]$ServerAddress,

    [switch]$SetPrivateProfile
)

$ErrorActionPreference = 'Stop'

if ($ServerAddress.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork -or
    [ipaddress]::IsLoopback($ServerAddress)) {
    throw 'Indica la dirección IPv4 de la computadora en la red local.'
}

$address = Get-NetIPAddress -AddressFamily IPv4 -IPAddress $ServerAddress.ToString()
$profile = Get-NetConnectionProfile -InterfaceIndex $address.InterfaceIndex

$firewallProfile = Get-NetFirewallProfile -PolicyStore ActiveStore -Name Private
if (-not $firewallProfile.Enabled -or $firewallProfile.DefaultInboundAction -eq 'Allow') {
    throw 'Activa el firewall del perfil privado con bloqueo entrante por defecto.'
}

if ($profile.NetworkCategory -eq 'Public' -and $SetPrivateProfile) {
    Set-NetConnectionProfile -InterfaceIndex $address.InterfaceIndex -NetworkCategory Private
} elseif ($profile.NetworkCategory -ne 'Private') {
    throw 'El adaptador de esta dirección debe estar conectado a una red privada de confianza.'
}

$ruleName = 'InventarioInteligente-LAN-HTTPS'
$existing = Get-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue
if ($existing) {
    $existing | Set-NetFirewallRule -Enabled True -Profile Private -Direction Inbound -Action Allow `
        -Protocol TCP -LocalPort 8443 -LocalAddress $ServerAddress.ToString() -RemoteAddress LocalSubnet
} else {
    New-NetFirewallRule -Name $ruleName -DisplayName 'Inventario Inteligente HTTPS en LAN' `
        -Enabled True -Profile Private -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8443 `
        -LocalAddress $ServerAddress.ToString() -RemoteAddress LocalSubnet | Out-Null
}
