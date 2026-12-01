param(
    [Parameter(Mandatory)][string]$Fixture,
    [Parameter(Mandatory)][string]$LogName,
    [Parameter(Mandatory)][ValidatePattern('^http://10\.0\.2\.2:18771/[A-Za-z0-9._-]+\.iso$')][string]$ISO
)

$ErrorActionPreference = 'Stop'
$Queue = Join-Path $Fixture 'apt-queue.txt'
$Log = Join-Path $Fixture $LogName

function Wait-For([string]$Pattern, [string]$Label, [int]$Seconds) {
    $Deadline = (Get-Date).AddSeconds($Seconds)
    do {
        $Text = (Get-Content -LiteralPath $Log | Select-Object -Skip $script:Cursor) -join "`n"
        if ($Text -match '(?m)^ERROR:|^Failed!|checksum failures found') {
            throw "Installer reported an error before $Label"
        }
        if ($Text -match $Pattern) { Write-Output $Label; return }
        Start-Sleep -Milliseconds 400
    } while ((Get-Date) -lt $Deadline)
    throw "Timed out waiting for $Label"
}

function Send([AllowEmptyString()][string]$Line) {
    Start-Sleep -Milliseconds 1300
    $script:Cursor = (Get-Content -LiteralPath $Log).Count
    [IO.File]::AppendAllText($Queue, $Line + "`n")
}

Send "add system image $ISO"
Wait-For 'What would you like to name this image\?' 'Normal installer accepted the ISO' 120
Send ''
Wait-For 'directory and config file\? \(Yes/No\) \[Yes\]' 'Current configuration directory offered for retention' 30
Send ''
Wait-For 'current configuration\? \(Yes/No\) \[Yes\]' 'Current configuration offered for retention' 35
Send ''
Wait-For '(?m)^Done[.]\s*$' 'Normal upgrade finished without installer errors' 150
