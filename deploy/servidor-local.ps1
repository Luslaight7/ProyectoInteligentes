param(
    [ValidateSet('Panel','Iniciar','Detener','Estado','Respaldar','ProbarRespaldo','InstalarAccesos')]
    [string]$Accion = 'Panel'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$runtime = Join-Path $root 'dist\servidor-local'
$backupRoot = Join-Path $runtime 'respaldos'
$localEnv = Join-Path $root '.env.servidor'
$psExe = Join-Path $PSHOME 'powershell.exe'
$taskName = 'Inventario Inteligente - servidor local'
$scriptFile = $PSCommandPath

function Get-DesktopInstall {
    @(
        (Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop')
        (Join-Path $env:ProgramFiles 'Docker\Docker')
    ) | Where-Object { Test-Path -LiteralPath (Join-Path $_ 'Docker Desktop.exe') } |
        Select-Object -First 1
}

function Invoke-Docker([string[]]$Arguments) {
    # Docker también escribe progreso normal en stderr.
    $ErrorActionPreference = 'Continue'
    $output = & $script:docker @Arguments 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw ("Docker terminó con código $LASTEXITCODE. " + (($output | Select-Object -Last 6) -join ' '))
    }
    $output | ForEach-Object { $_.ToString() }
}

function Wait-Docker {
    $desktop = Get-DesktopInstall
    if (-not $desktop) { throw 'Docker Desktop no está instalado.' }
    if (-not (Get-Process -Name 'Docker Desktop' -ErrorAction SilentlyContinue)) {
        Start-Process -FilePath (Join-Path $desktop 'Docker Desktop.exe') -WindowStyle Hidden
    }
    for ($attempt = 0; $attempt -lt 40; $attempt++) {
        try { Invoke-Docker @('info','--format','{{.ServerVersion}}') | Out-Null; return }
        catch { Start-Sleep -Seconds 3 }
    }
    throw 'Docker Desktop todavía está arrancando. Verifica que esté abierto y pulsa Iniciar de nuevo.'
}

function Initialize-Compose {
    if (-not (Test-Path -LiteralPath $localEnv)) {
        throw 'Falta .env.servidor. Consulta la sección Servidor local de ejecutar_proyecto.md.'
    }
    $desktop = Get-DesktopInstall
    if ($desktop) { $env:PATH = (Join-Path $desktop 'resources\bin') + ';' + $env:PATH }
    $script:docker = (Get-Command docker.exe -ErrorAction Stop).Source
    $script:compose = @(
        'compose','--project-directory',$root,'--project-name','inventario-inteligente',
        '--env-file',(Join-Path $root '.env'),'--env-file',$localEnv,
        '-f',(Join-Path $root 'compose.yaml'),'-f',(Join-Path $root 'compose.lan.yaml'),
        '-f',(Join-Path $root 'compose.ai.yaml')
    )
    $config = Get-Content -LiteralPath $localEnv
    if ($config -match '^FCM_(PROJECT|CREDENTIALS_FILE)\s*=\s*\S') {
        $script:compose += @('-f',(Join-Path $root 'compose.firebase.yaml'))
    }
}

function Invoke-Compose([string[]]$Arguments) {
    Invoke-Docker ($script:compose + $Arguments)
}

function Get-ServerStatus {
    $services = Invoke-Compose @('ps','--all','--format','json') |
        ForEach-Object { ConvertFrom-Json -InputObject $_ }
    foreach ($name in 'gateway','api','db','ai-training','notifications') {
        $service = $services | Where-Object Service -eq $name | Select-Object -First 1
        if (-not $service) { "$name : sin iniciar"; continue }
        $health = if ($service.Health) { " ($($service.Health))" } else { '' }
        "$name : $($service.State)$health"
    }
}

function Wait-LanHealth {
    $binding = Invoke-Compose @('port','gateway','8443') | Select-Object -Last 1
    if ($binding -notmatch '^\d{1,3}(\.\d{1,3}){3}:\d+$') { throw 'El acceso LAN no tiene una dirección HTTPS.' }
    $certificate = Join-Path $root 'inventario-lan.crt'
    $gateway = Invoke-Compose @('ps','-q','gateway')
    for ($attempt = 0; $attempt -lt 36; $attempt++) {
        if (-not (Test-Path -LiteralPath $certificate)) {
            try {
                Invoke-Docker @('cp','--quiet',"${gateway}:/data/caddy/pki/authorities/local/root.crt",$certificate) | Out-Null
            } catch {
                Start-Sleep -Seconds 2
                continue
            }
        }
        $response = & curl.exe --noproxy '*' --ssl-revoke-best-effort --cacert $certificate --fail --silent --max-time 3 "https://$binding/health"
        if ($LASTEXITCODE -eq 0) {
            $health = $response | ConvertFrom-Json
            if ($health.status -eq 'ok' -and $health.database -eq 'ok') { return }
        }
        Start-Sleep -Seconds 2
    }
    throw 'Los servicios arrancaron, pero HTTPS todavía no valida. Revisa la dirección y el certificado de la instalación.'
}

function Backup-Server {
    New-Item -ItemType Directory -Path $backupRoot -Force | Out-Null
    $stamp = (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + ([guid]::NewGuid().ToString('N').Substring(0,8))
    $staging = Join-Path $backupRoot ($stamp + '.tmp')
    $destination = Join-Path $backupRoot $stamp
    New-Item -ItemType Directory -Path $staging | Out-Null
    $db = Invoke-Compose @('ps','-q','db')
    $ai = Invoke-Compose @('ps','-q','ai-training')
    if (-not $db -or -not $ai) { throw 'Inicia PostgreSQL y la IA antes de respaldar.' }
    $dbFile = "/tmp/inventario-$stamp.dump"
    $aiFile = "/tmp/inventario-$stamp.tar.gz"
    try {
        Invoke-Docker @('exec',$db,'sh','-ec','pg_dump --format=custom --username="$POSTGRES_USER" --dbname="$POSTGRES_DB" --file="$1"','backup',$dbFile) | Out-Null
        Invoke-Docker @('exec',$db,'pg_restore','--list',$dbFile) | Out-Null
        Invoke-Docker @('cp','--quiet',"${db}:$dbFile",(Join-Path $staging 'inventario.dump')) | Out-Null
        Invoke-Docker @('exec',$ai,'tar','-czf',$aiFile,'-C','/home/appuser','ai-models') | Out-Null
        Invoke-Docker @('exec',$ai,'tar','-tzf',$aiFile) | Out-Null
        Invoke-Docker @('cp','--quiet',"${ai}:$aiFile",(Join-Path $staging 'modelos.tar.gz')) | Out-Null
        Invoke-Docker @('cp','--quiet',"${ai}:/reviewed/observations.csv",(Join-Path $staging 'observations.csv')) | Out-Null
        Move-Item -LiteralPath $staging -Destination $destination
        "Respaldo guardado en $destination"
    } finally {
        try { Invoke-Docker @('exec',$db,'rm','-f',$dbFile) | Out-Null } catch { Write-Warning $_.Exception.Message }
        try { Invoke-Docker @('exec',$ai,'rm','-f',$aiFile) | Out-Null } catch { Write-Warning $_.Exception.Message }
    }
}

function Test-ServerBackup {
    $latest = Get-ChildItem -LiteralPath $backupRoot -Directory -ErrorAction SilentlyContinue |
        Where-Object Name -match '^\d{8}-\d{6}-[a-f0-9]{8}$' |
        Sort-Object Name -Descending | Select-Object -First 1
    if (-not $latest) { throw 'Todavía no existe un respaldo completo.' }
    $db = Invoke-Compose @('ps','-q','db')
    if (-not $db) { throw 'Inicia PostgreSQL antes de probar el respaldo.' }
    $image = Invoke-Docker @('inspect','--format','{{.Image}}',$db)
    $probe = 'inventario-restore-' + [guid]::NewGuid().ToString('N')
    # Red y almacenamiento temporales. Nunca se restaura sobre el inventario en uso.
    Invoke-Docker @('run','-d','--rm','--pull=never','--network','none','--name',$probe,
        '--tmpfs','/var/lib/postgresql/data','-e','POSTGRES_HOST_AUTH_METHOD=trust',$image) | Out-Null
    try {
        $ready = $false
        for ($attempt = 0; $attempt -lt 25; $attempt++) {
            try {
                Invoke-Docker @('exec',$probe,'pg_isready','-h','127.0.0.1','-U','postgres') | Out-Null
                $ready = $true
                break
            } catch { Start-Sleep -Seconds 1 }
        }
        if (-not $ready) { throw 'No arrancó PostgreSQL temporal.' }
        Invoke-Docker @('cp','--quiet',(Join-Path $latest.FullName 'inventario.dump'),"${probe}:/tmp/inventario.dump") | Out-Null
        Invoke-Docker @('exec',$probe,'createdb','-U','postgres','inventario_prueba') | Out-Null
        Invoke-Docker @('exec',$probe,'pg_restore','--exit-on-error','--single-transaction','--no-owner','--no-acl',
            '-U','postgres','-d','inventario_prueba','/tmp/inventario.dump') | Out-Null
        Invoke-Docker @('exec',$probe,'psql','-X','-U','postgres','-d','inventario_prueba','-v','ON_ERROR_STOP=1',
            '-c',"SELECT version_num AS revision FROM alembic_version; SELECT count(*) AS materiales FROM materials;")
        'Restauración de prueba verificada.'
    } finally {
        Invoke-Docker @('stop','-t','3',$probe) | Out-Null
    }
}

function Write-Shortcut([string]$Path, [string]$Mode) {
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($Path)
    $shortcut.TargetPath = $psExe
    $shortcut.Arguments = "-WindowStyle Hidden -NoProfile -STA -ExecutionPolicy RemoteSigned -File `"$scriptFile`" -Accion $Mode"
    $shortcut.WorkingDirectory = $root
    $shortcut.Description = $taskName
    $shortcut.Save()
}

function Install-Shortcuts {
    $desktop = [Environment]::GetFolderPath('DesktopDirectory')
    $startup = [Environment]::GetFolderPath('Startup')
    Write-Shortcut (Join-Path $desktop 'Servidor de Inventario Inteligente.lnk') 'Panel'
    Write-Shortcut (Join-Path $startup 'Inventario Inteligente - iniciar servidor.lnk') 'Iniciar'
    'Acceso directo y arranque al iniciar sesión configurados.'
}

function Show-ServerPanel {
    Add-Type -AssemblyName System.Windows.Forms,System.Drawing
    [Windows.Forms.Application]::EnableVisualStyles()
    $form = New-Object Windows.Forms.Form
    $form.Text = 'Servidor de Inventario Inteligente'
    $form.StartPosition = 'CenterScreen'
    $form.Size = [Drawing.Size]::new(700,365)
    $buttons = New-Object Windows.Forms.FlowLayoutPanel
    $buttons.Dock = 'Top'
    $buttons.AutoSize = $true
    $form.Controls.Add($buttons)
    $status = New-Object Windows.Forms.TextBox
    $status.Multiline = $true
    $status.ReadOnly = $true
    $status.ScrollBars = 'Vertical'
    $status.Dock = 'Fill'
    $form.Controls.Add($status)
    $status.BringToFront()
    $timer = New-Object Windows.Forms.Timer
    $timer.Interval = 400
    $state = @{ Process = $null }
    $timer.Add_Tick({
        if (-not $state.Process.HasExited) { return }
        $timer.Stop()
        $status.Text = (Get-Content -LiteralPath $state.Output -Raw -ErrorAction SilentlyContinue) +
            (Get-Content -LiteralPath $state.Error -Raw -ErrorAction SilentlyContinue)
        foreach ($control in $buttons.Controls) { $control.Enabled = $true }
    })
    foreach ($mode in 'Iniciar','Detener','Estado','Respaldar','ProbarRespaldo') {
        $button = New-Object Windows.Forms.Button
        $button.Text = if ($mode -eq 'ProbarRespaldo') { 'Probar respaldo' } else { $mode }
        $button.Tag = $mode
        $button.AutoSize = $true
        $button.Add_Click({
            param($sender)
            foreach ($control in $buttons.Controls) { $control.Enabled = $false }
            $status.Text = 'Operación en curso…'
            $id = [guid]::NewGuid().ToString('N')
            $state.Output = Join-Path $runtime "$id.log"
            $state.Error = Join-Path $runtime "$id.error.log"
            $worker = @{
                FilePath = $psExe
                WindowStyle = 'Hidden'
                PassThru = $true
                ArgumentList = "-NoProfile -ExecutionPolicy RemoteSigned -File `"$scriptFile`" -Accion $($sender.Tag)"
                RedirectStandardOutput = $state.Output
                RedirectStandardError = $state.Error
            }
            $state.Process = Start-Process @worker
            $timer.Start()
        })
        $buttons.Controls.Add($button)
    }
    try { [void]$form.ShowDialog() } finally { $timer.Dispose(); $form.Dispose() }
}

New-Item -ItemType Directory -Path $runtime -Force | Out-Null
try {
    if ($Accion -eq 'Panel') { Show-ServerPanel; exit 0 }
    if ($Accion -eq 'InstalarAccesos') { Install-Shortcuts; exit 0 }
    Initialize-Compose
    $mutex = [Threading.Mutex]::new($false, 'Local\InventarioInteligente-Servidor')
    try {
        try { $locked = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $locked = $true }
        if (-not $locked) { throw 'Ya hay otra operación del servidor en curso.' }
        switch ($Accion) {
            'Iniciar' {
                Wait-Docker
                Invoke-Compose @('up','-d','--no-build','--pull','never','--wait','--wait-timeout','120') | Out-Null
                Wait-LanHealth
                Get-ServerStatus
            }
            'Detener' { Invoke-Compose @('stop') | Out-Null; Get-ServerStatus }
            'Estado' { Get-ServerStatus }
            'Respaldar' { Backup-Server }
            'ProbarRespaldo' { Test-ServerBackup }
        }
    } finally {
        if ($locked) { $mutex.ReleaseMutex() }
        $mutex.Dispose()
    }
} catch {
    Write-Error -ErrorAction Continue $_.Exception.Message
    exit 1
}
