# Forward a Claude Code hook event (JSON on stdin) to Byte, the desktop pet.
# Never blocks Claude Code: 1 s timeout, prints nothing, always exits 0 (even if Byte isn't running).
# Works in Windows PowerShell 5.1 and PowerShell 7+.
$ErrorActionPreference = 'SilentlyContinue'
try {
    $body = [Console]::In.ReadToEnd()
    $dir = if ($env:BYTEBUDDY_HOME) { $env:BYTEBUDDY_HOME } else { Join-Path $env:APPDATA 'ByteBuddy' }
    $token = (Get-Content -Raw -LiteralPath (Join-Path $dir 'token')).Trim()
    $port = 47770
    $portFile = Join-Path $dir 'port'
    if (Test-Path -LiteralPath $portFile) { $port = [int](Get-Content -Raw -LiteralPath $portFile).Trim() }
    $req = @{
        Uri         = "http://127.0.0.1:$port/hook"
        Method      = 'Post'
        TimeoutSec  = 1
        ContentType = 'application/json'
        Headers     = @{ 'X-Byte-Token' = $token }
        Body        = [Text.Encoding]::UTF8.GetBytes($body)
    }
    if ($PSVersionTable.PSVersion.Major -ge 7) { $req.NoProxy = $true }
    else { [System.Net.WebRequest]::DefaultWebProxy = New-Object System.Net.WebProxy }
    if ($PSVersionTable.PSVersion.Major -lt 6) { $req.UseBasicParsing = $true }
    Invoke-WebRequest @req | Out-Null
} catch { }
exit 0
