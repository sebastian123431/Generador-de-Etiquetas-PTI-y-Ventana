param(
    [Uri]$Servidor,
    [switch]$Configurar,
    [switch]$ConCifradoHmac
)

$ErrorActionPreference = 'Stop'
$carpetaDatos = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'GeneradorEtiquetas'
$archivoConexion = Join-Path $carpetaDatos 'conexion-web.json'
$ejecutableEtiquetas = Join-Path $PSScriptRoot 'Generador de Etiquetas PTI y Ventana.exe'
$servidorLan = [Uri]'http://192.168.3.30:8000'
$formato = '\A[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\.[0-9a-f]{64}\z'

function Obtener-Instalacion($conexion) {
    if ($conexion.Instalacion -match '\A[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\z') {
        return $conexion.Instalacion
    }
    foreach ($protegido in $conexion.TokenProtegido, $conexion.CryptoProtegido) {
        if ($protegido) {
            $clave = ConvertTo-SecureString -String $protegido
            $credencial = ([PSCredential]::new('WinForms', $clave)).GetNetworkCredential().Password
            if ($credencial -match $formato) {
                return $credencial.Substring(0, 36)
            }
        }
    }
    return [Guid]::NewGuid().ToString('D')
}

if (-not (Test-Path -LiteralPath $ejecutableEtiquetas -PathType Leaf)) {
    throw 'Abre este script desde la misma carpeta que el ejecutable del generador.'
}

$hayConexion = Test-Path -LiteralPath $archivoConexion -PathType Leaf
$datosNuevos = $null
if ($Configurar -or -not $hayConexion) {
    if ($null -eq $Servidor) {
        $Servidor = $servidorLan
        $ConCifradoHmac = $true
    }
    $esquemaValido = $null -ne $Servidor -and $Servidor.IsAbsoluteUri -and
        ($Servidor.Scheme -eq 'https' -or ($ConCifradoHmac -and $Servidor.Scheme -eq 'http')) -and
        $Servidor.AbsolutePath -eq '/' -and -not $Servidor.UserInfo -and -not $Servidor.Query -and -not $Servidor.Fragment
    if (-not $esquemaValido) {
        throw 'Indica la dirección HTTPS del portal (o HTTP con -ConCifradoHmac) con -Servidor, sin ruta.'
    }

    $datosNuevos = @{ Servidor = $Servidor.GetLeftPart([UriPartial]::Authority) }
    if ($ConCifradoHmac -or $Servidor.Scheme -eq 'http') {
        $conexionAnterior = if ($hayConexion) { Get-Content -LiteralPath $archivoConexion -Raw | ConvertFrom-Json }
        $claveFija = Read-Host 'Clave HMAC fija del proyecto (64 dígitos hexadecimales)' -AsSecureString
        $textoClave = ([PSCredential]::new('WinForms', $claveFija)).GetNetworkCredential().Password
        if ($textoClave -notmatch '\A[0-9a-f]{64}\z') {
            throw 'La clave HMAC debe tener 64 caracteres hexadecimales.'
        }
        $datosNuevos.Instalacion = Obtener-Instalacion $conexionAnterior
        $datosNuevos.ClaveFijaProtegida = ConvertFrom-SecureString -SecureString $claveFija
    } else {
        $credencialEtiquetas = Read-Host 'Credencial de esta instalación (UUID.hex)' -AsSecureString
        $textoCredencial = ([PSCredential]::new('WinForms', $credencialEtiquetas)).GetNetworkCredential().Password
        if ($textoCredencial -notmatch $formato) {
            throw 'Revisa el formato de la credencial entregada para esta instalación.'
        }
        $datosNuevos.TokenProtegido = ConvertFrom-SecureString -SecureString $credencialEtiquetas
    }
}

if ($datosNuevos) {
    New-Item -ItemType Directory -Force -Path $carpetaDatos | Out-Null
    $temporal = Join-Path $carpetaDatos ([IO.Path]::GetRandomFileName())
    try {
        $datosNuevos | ConvertTo-Json -Compress | Set-Content -LiteralPath $temporal -Encoding UTF8
        if ($hayConexion) {
            [IO.File]::Replace($temporal, $archivoConexion, [NullString]::Value)
        } else {
            [IO.File]::Move($temporal, $archivoConexion)
        }
    } finally {
        if (Test-Path -LiteralPath $temporal) { Remove-Item -LiteralPath $temporal }
    }
}

$datosConexion = Get-Content -LiteralPath $archivoConexion -Raw | ConvertFrom-Json
$arranqueEtiquetas = [System.Diagnostics.ProcessStartInfo]::new($ejecutableEtiquetas)
$arranqueEtiquetas.WorkingDirectory = $PSScriptRoot
$arranqueEtiquetas.UseShellExecute = $false
$arranqueEtiquetas.EnvironmentVariables['PTI_SYNC_URL'] = $datosConexion.Servidor
foreach ($nombre in 'PTI_SYNC_TOKEN','PTI_SYNC_CRYPTO_KEY','PTI_SYNC_FIXED_KEY','PTI_SYNC_INSTALL','PTI_SYNC_FALLBACK_URL') {
    $arranqueEtiquetas.EnvironmentVariables.Remove($nombre)
}
if ($datosConexion.TokenProtegido) {
    $credencialEtiquetas = ConvertTo-SecureString -String $datosConexion.TokenProtegido
    $arranqueEtiquetas.EnvironmentVariables['PTI_SYNC_TOKEN'] = ([PSCredential]::new('WinForms', $credencialEtiquetas)).GetNetworkCredential().Password
}
if ($datosConexion.ClaveFijaProtegida) {
    $claveFija = ConvertTo-SecureString -String $datosConexion.ClaveFijaProtegida
    $arranqueEtiquetas.EnvironmentVariables['PTI_SYNC_FIXED_KEY'] = ([PSCredential]::new('WinForms', $claveFija)).GetNetworkCredential().Password
    $arranqueEtiquetas.EnvironmentVariables['PTI_SYNC_INSTALL'] = $datosConexion.Instalacion
} elseif ($datosConexion.CryptoProtegido) {
    $claveCrypto = ConvertTo-SecureString -String $datosConexion.CryptoProtegido
    $arranqueEtiquetas.EnvironmentVariables['PTI_SYNC_CRYPTO_KEY'] = ([PSCredential]::new('WinFormsCrypto', $claveCrypto)).GetNetworkCredential().Password
}
[System.Diagnostics.Process]::Start($arranqueEtiquetas) | Out-Null
