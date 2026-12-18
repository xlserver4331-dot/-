# 仅供学习参考。在独立临时目录里打包、列出、解包并校验自建的明文样例。
[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [string]$UnrealPak
)

$ErrorActionPreference = 'Stop'
$tool = (Resolve-Path -LiteralPath $UnrealPak).ProviderPath
$lab = Join-Path ([IO.Path]::GetTempPath()) ('cs2-pak-lab-' + [guid]::NewGuid().ToString('N'))
$source = Join-Path $lab 'sample.txt'
$archive = Join-Path $lab 'study.pak'
$manifest = Join-Path $lab 'files.txt'
$target = Join-Path $lab 'out'

function Invoke-Pak {
    param([string[]]$Arguments)
    & $tool @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "UnrealPak failed ($LASTEXITCODE). See $lab"
    }
}

[IO.Directory]::CreateDirectory($lab) | Out-Null
[IO.File]::WriteAllText($source, "CS2 study sample. Made locally for a round-trip test.")
[IO.File]::WriteAllText($manifest, ('"{0}" "../../../Study/Content/sample.txt"' -f $source))
Invoke-Pak -Arguments @($archive, "-Create=$manifest")
Invoke-Pak -Arguments @($archive, '-List')
Invoke-Pak -Arguments @($archive, '-Test')
Invoke-Pak -Arguments @($archive, '-Extract', $target)

$files = @(Get-ChildItem -LiteralPath $target -Recurse -File)
if ($files.Count -ne 1 -or $files[0].Name -ne 'sample.txt') {
    throw "Unexpected extracted files in $target"
}
$before = (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash
$after = (Get-FileHash -LiteralPath $files[0].FullName -Algorithm SHA256).Hash
if ($before -ne $after) {
    throw "Unpacked bytes differ in $lab"
}
[PSCustomObject]@{ Result = 'PASS'; SHA256 = $after; Directory = $lab }
