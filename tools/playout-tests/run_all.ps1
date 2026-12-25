# Runs the PlayOut fork live tests: starts the built server with a test config, runs the
# check scripts, stops the server. Prints the summary line of each script and every failed check.
#
#   powershell -File tools\playout-tests\run_all.ps1 [-ExeDir build\shell\Release] [-PlayOutDir D:\AetherSuite\PlayOut] [-Label <name>]
#
# -Label keeps the logs, the advisory pictures and the audio table in captures\<name>, to compare two builds.
param(
    [string]$ExeDir = (Join-Path $PSScriptRoot '..\..\build\shell\Release'),
    [string]$PlayOutDir = 'D:\AetherSuite\PlayOut',
    [string]$Label = 'last',
    [string[]]$Scripts = @('harness.py', 'first_frame.py', 'extra.py', 'regress.py', 'fillers.py',
                            'failed.py', 'fault.py', 'depth.py', 'cg_escape.py', 'cg_load.py', 'cg_stuck.py', 'damaged.py', 'leak.py',
                            'audio_streams.py')
)
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$ExeDir = (Resolve-Path $ExeDir).Path

# The config needs absolute paths: write it from the template next to this script.
$template = Get-Content (Join-Path $here 'casparcg.config.template') -Raw
Set-Content -Path (Join-Path $here 'casparcg.config') -Value ($template -replace '@TESTDIR@', ($here -replace '\\', '/')) -Encoding utf8

if (-not (Test-Path (Join-Path $here 'media\clipa.mov'))) {
    python -I (Join-Path $here 'make_media.py') | Out-Null
}

# regress.py loads PlayOut's advisory template as a real CG ADD.
$advisory = Join-Path $PlayOutDir 'public\templates\playout\advisory.html'
if (Test-Path $advisory) {
    # The whole folder: without vendor\gsap.min.js the template throws and draws no animation.
    New-Item -ItemType Directory -Force (Join-Path $here 'template') | Out-Null
    Copy-Item (Split-Path $advisory) (Join-Path $here 'template') -Recurse -Force
} else {
    Write-Warning "No advisory.html under $PlayOutDir. The rating checks need it: pass -PlayOutDir."
}

Remove-Item (Join-Path $here 'rec*.mkv') -ErrorAction SilentlyContinue

$server = Start-Process -FilePath (Join-Path $ExeDir 'casparcg.exe') -ArgumentList "`"$here\casparcg.config`"" `
    -WorkingDirectory $ExeDir -WindowStyle Hidden -PassThru
try {
    Start-Sleep -Seconds 7
    foreach ($script in ($Scripts -split ',')) {  # powershell -File passes a,b as one string
        $log = Join-Path $here ($script -replace '\.py$', '.log')
        $arguments = @(switch ($script) { 'cg_escape.py' { $Label } 'audio_streams.py' { Join-Path $here "audio_$Label.json" } })
        $ErrorActionPreference = 'Continue'  # a Python traceback on stderr must not end the run
        python -I (Join-Path $here $script) @arguments *> $log
        $ErrorActionPreference = 'Stop'
        $summary = Select-String -Path $log -Pattern 'checks passed' | Select-Object -Last 1
        "{0,-17} {1}" -f $script, $summary.Line
        Select-String -Path $log -Pattern '^FAIL|^Traceback|Error:' | ForEach-Object { '    ' + $_.Line }
        Copy-Item $log (New-Item -ItemType Directory -Force (Join-Path $here "captures\$Label\logs")) -Force
    }
} finally {
    Stop-Process -Id $server.Id -Force
}

# With servers of its own. Not at once: the one above must have left the folder of the CEF cache.
Start-Sleep -Seconds 3
$log = Join-Path $here 'restart.log'
$ErrorActionPreference = 'Continue'
python -I (Join-Path $here 'restart.py') $ExeDir *> $log
$summary = Select-String -Path $log -Pattern 'checks passed' | Select-Object -Last 1
"{0,-17} {1}" -f 'restart.py', $summary.Line
Select-String -Path $log -Pattern '^FAIL|^Traceback|Error:' | ForEach-Object { '    ' + $_.Line }
Copy-Item $log (Join-Path $here "captures\$Label\logs") -Force
