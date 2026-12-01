param(
    [Parameter(Mandatory)][string]$Fixture,
    [Parameter(Mandatory)][ValidateSet('live', 'installed')][string]$Phase
)

$ErrorActionPreference = 'Stop'
$Queue = Join-Path $Fixture 'commands.queue'
$Log = Join-Path $Fixture "$Phase.log"
$Credential = Join-Path $Fixture 'fresh-admin.private'
$script:Cursor = 0

function Wait-For([string]$Pattern, [string]$Label, [int]$Seconds = 25) {
    $Deadline = (Get-Date).AddSeconds($Seconds)
    do {
        $Lines = @(Get-Content -LiteralPath $Log | Select-Object -Skip $script:Cursor)
        $Text = ($Lines -join "`n") -replace '\x1b\[[0-9;?]*[A-Za-z]', ''
        if ($Text -match '(?im)^ERROR:|Login incorrect|Authentication token manipulation error') {
            throw "Guest reported an error before $Label"
        }
        if ($Text -match $Pattern) {
            Write-Output $Label
            return
        }
        Start-Sleep -Milliseconds 400
    } while ((Get-Date) -lt $Deadline)
    throw "Timed out waiting for $Label"
}

function Send([AllowEmptyString()][string]$Line) {
    Start-Sleep -Milliseconds 1250
    $script:Cursor = (Get-Content -LiteralPath $Log).Count
    [IO.File]::AppendAllText($Queue, $Line + "`n")
}

Wait-For 'Finished system-configure.service' 'System configuration finished' 180
Wait-For '(?m)login:\s*$' 'Serial getty ready' 65
if ($Phase -eq 'installed') {
    Send 'revivaltest'
    Wait-For '(?m)^Password:\s*$' 'Installed login prompted for password'
    Send '@admin-password'
    Wait-For 'revivaltest@[^:]+:~\$\s*$' 'Installed administrator authenticated' 35
    Send 'findmnt /boot/grub -no TARGET,SOURCE; dpkg-query -W vyatta-image-tools'
    Wait-For '(?m)^vyatta-image-tools\s+5\.57\s*$' 'Installed image-tools version is 5.57' 25
    $Text = ((Get-Content -LiteralPath $Log | Select-Object -Skip $script:Cursor) -join "`n") -replace '\x1b\[[0-9;?]*[A-Za-z]', ''
    if ($Text -notmatch '(?m)^/boot/grub\s+/dev/vda2\[/boot/grub\]') {
        throw 'Expected boot partition bind mount was not found'
    }
    Write-Output 'Installed GRUB mount is active'
    exit 0
}

if (Test-Path -LiteralPath $Credential) { throw 'Use a new install fixture' }
$Generated = 'NuD-' + [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(18)) + '-p6'
[IO.File]::WriteAllText($Credential, $Generated)
Send 'vyatta'
Wait-For '(?m)^Password:\s*$' 'Stock login prompted for password'
Send 'vyatta'
Wait-For 'vyatta@[^:]+:~\$\s*$' 'Stock live administrator authenticated' 35
Send 'install image'
Wait-For 'What would you like to name this image\?' 'Installer started'

$Prompts = @(
    @{ Response = ''; Pattern = 'Which one should I copy\?'; Label = 'Configuration copy prompt' },
    @{ Response = ''; Pattern = 'Enter username for administrator account:'; Label = 'Administrator username prompt' },
    @{ Response = 'revivaltest'; Pattern = "Enter password for user 'revivaltest':"; Label = 'Installer password prompt' },
    @{ Response = '@admin-password'; Pattern = "Retype password for user 'revivaltest':"; Label = 'Installer password confirmation' },
    @{ Response = '@admin-password'; Pattern = 'Enter the desired system console'; Label = 'Console prompt' },
    @{ Response = ''; Pattern = 'Enter the console speed'; Label = 'Console speed prompt' },
    @{ Response = ''; Pattern = 'setup a grub password'; Label = 'GRUB password option' },
    @{ Response = ''; Pattern = 'enable a reduced grub layout'; Label = 'GRUB layout option' },
    @{ Response = ''; Pattern = 'Install the image on\? \[vda\]'; Label = 'Detected the disposable virtio disk' },
    @{ Response = ''; Pattern = 'Disk label type'; Label = 'Partition table prompt' },
    @{ Response = ''; Pattern = 'Partition \(Auto/Parted\)'; Label = 'Automatic partition prompt' },
    @{ Response = ''; Pattern = 'Size of BIOS_BOOT partition'; Label = 'BIOS partition prompt' },
    @{ Response = ''; Pattern = 'allocate for the vRouter partition'; Label = 'Router partition prompt' },
    @{ Response = ''; Pattern = 'Size of the log partition'; Label = 'Log partition prompt' },
    @{ Response = ''; Pattern = 'Print final partition sizes'; Label = 'Partition review option' },
    @{ Response = ''; Pattern = 'Continue \(Yes/No\) \[No\]'; Label = 'Installer partition confirmation' }
)
foreach ($Step in $Prompts) { Send $Step.Response; Wait-For $Step.Pattern $Step.Label }
Send 'Yes'
Wait-For '(?m)^Done[.]\s*$' 'Fresh install completed' 180
Send 'poweroff'
Wait-For 'Proceed with poweroff' 'Guest poweroff confirmation'
Send 'yes'
Wait-For 'reboot: Power down' 'Guest shut down cleanly' 60
