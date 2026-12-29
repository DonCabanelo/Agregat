$ErrorActionPreference = 'Stop'
Write-Host 'Official CLI installers'
Write-Host '1 - Codex'
Write-Host '2 - Google Antigravity'
Write-Host '3 - Kiro'
Write-Host '4 - All'
$choice = Read-Host 'Select'
$installers = @{
    '1' = 'https://chatgpt.com/codex/install.ps1'
    '2' = 'https://antigravity.google/cli/install.ps1'
    '3' = 'https://cli.kiro.dev/install.ps1'
}
try {
    if ($choice -eq '4') { $selected = @('1','2','3') }
    elseif ($installers.ContainsKey($choice)) { $selected = @($choice) }
    else { throw 'Invalid selection.' }
    foreach ($item in $selected) {
        $url = $installers[$item]
        Write-Host "Running official installer: $url"
        $script = Invoke-RestMethod -Uri $url
        Invoke-Expression $script
    }
    Write-Host 'Restart Agregat after installation to refresh PATH.'
} catch {
    Write-Error $_
    exit 1
}
