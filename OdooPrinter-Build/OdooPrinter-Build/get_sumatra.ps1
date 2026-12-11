# Downloads SumatraPDF portable (64-bit) and saves it as SumatraPDF.exe in this folder.
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Set-Location -Path $PSScriptRoot

$versions = @('3.6.1', '3.6', '3.5.2')
foreach ($v in $versions) {
    $url = "https://www.sumatrapdfreader.org/dl/rel/$v/SumatraPDF-$v-64.zip"
    try {
        Write-Host "    versuche $url"
        Invoke-WebRequest -Uri $url -OutFile 'sumatra.zip' -UseBasicParsing
        Expand-Archive -Path 'sumatra.zip' -DestinationPath 'sumatra_tmp' -Force
        $exe = Get-ChildItem 'sumatra_tmp' -Filter 'SumatraPDF*.exe' | Select-Object -First 1
        Copy-Item $exe.FullName 'SumatraPDF.exe' -Force
        Remove-Item 'sumatra.zip', 'sumatra_tmp' -Recurse -Force -ErrorAction SilentlyContinue
        Write-Host "    SumatraPDF $v geladen."
        exit 0
    }
    catch {
        Write-Host "    nicht verfuegbar: $($_.Exception.Message)"
        Remove-Item 'sumatra.zip', 'sumatra_tmp' -Recurse -Force -ErrorAction SilentlyContinue
    }
}
exit 1
