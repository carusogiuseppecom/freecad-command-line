param(
    [string]$FreeCAD = 'C:\Program Files\FreeCAD 26.3\bin\FreeCAD.exe',
    [string]$OutputDirectory = (Join-Path ([IO.Path]::GetTempPath()) ('FreeCAD-AssemblyQA-' + [guid]::NewGuid().ToString('N'))),
    [ValidateSet('drawing_measure','navigation','modeling','transforms','exchange')]
    [string[]]$Suite = @('drawing_measure','navigation','modeling','transforms','exchange'),
    [string]$AddonRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
)

$ErrorActionPreference = 'Stop'
$executable = (Resolve-Path -LiteralPath $FreeCAD).Path
$modulePath = (Resolve-Path -LiteralPath $AddonRoot).Path
$output = (New-Item -Path $OutputDirectory -ItemType Directory).FullName
$settings = @('FREECAD_USER_HOME','FCL_ASSEMBLY_QA_OUTPUT','FCL_ASSEMBLY_SUITE','FCL_ASSEMBLY_MODULE')
$prior = @{}
$failed = @()
foreach ($key in $settings) { $prior[$key] = [Environment]::GetEnvironmentVariable($key) }

try {
    foreach ($name in $Suite) {
        $profileDir = (New-Item -Path (Join-Path $output $name) -ItemType Directory).FullName
        $env:FREECAD_USER_HOME = $profileDir
        $env:FCL_ASSEMBLY_QA_OUTPUT = $profileDir
        $env:FCL_ASSEMBLY_SUITE = $name
        $env:FCL_ASSEMBLY_MODULE = $modulePath
        $macro = 'commands.FCMacro'
        $resultFile = "$name.json"
        if ($name -eq 'navigation') {
            $macro = 'navigation.FCMacro'
            $resultFile = 'navigation-results.json'
        }
        Write-Output "FreeCAD · $name"
        $argsForCad = '-u "{0}" -s "{1}" "{2}"' -f (Join-Path $profileDir 'user.cfg'),
            (Join-Path $profileDir 'system.cfg'), (Join-Path $PSScriptRoot $macro)
        $process = Start-Process -FilePath $executable -ArgumentList $argsForCad -PassThru -WindowStyle Hidden
        $process.WaitForExit()
        $reportFile = Join-Path $profileDir $resultFile
        if ($process.ExitCode -ne 0 -or !(Test-Path -LiteralPath $reportFile) -or
                !(Test-Path -LiteralPath (Join-Path $profileDir 'completed'))) {
            $failed += $name
            continue
        }
        $reports = @($reportFile)
        if ($name -eq 'transforms') { $reports += Join-Path $profileDir 'placement-warnings.json' }
        foreach ($path in $reports) {
            $report = Get-Content -Raw -Encoding UTF8 -LiteralPath $path | ConvertFrom-Json
            $rows = if ($report -is [array]) { $report } else { $report.psobject.Properties.Value }
            foreach ($row in $rows) {
                if ($row.ok -eq $false -or $row.status -in @('fail','failed','error','constrained')) {
                    $failed += $name
                    break
                }
            }
        }
    }
}
finally {
    foreach ($key in $settings) { [Environment]::SetEnvironmentVariable($key, $prior[$key]) }
}
Write-Output "Report JSON · $output"
if ($failed.Count) { throw ('Verificare i risultati di ' + ($failed -join ', ')) }
