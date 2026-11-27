[CmdletBinding()]
param(
    [string]$OrbisPubCmd = "",
    [switch]$StageOnly
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$root = $PSScriptRoot
$full = Join-Path $root "work/raw_fullgame"
$back = Join-Path $root "work/raw_backport"
$release = Join-Path $root "output/PS4_Remaster"
$afr = Join-Path $release "AFR/CUSA59651"
$stage = Join-Path $root "work/build_final_pkg"
$image = Join-Path $stage "Image0"
$gp4 = Join-Path $stage "Dino.Crisis.2.Remaster.gp4"
$utf8 = [System.Text.UTF8Encoding]::new($false)
$edition = "Dino.Crisis.2_CUSA59651_Remaster_Ultimate_PT-BR.pkg"
$pkg = Join-Path $release $edition


$tmp = Join-Path $root "work/pkg_tmp"
$custom = Join-Path $release "sce_sys_custom"
# Sc0 generated assets are deliberately absent from this allowlist.
$systemFiles = @("param.sfo","keystone","icon0.png","icon0_00.png","pic0.png","pic1.png","snd0.at9",
    "pronunciation.xml","pronunciation.sig","save_data.png","shareparam.json","npbind.dat")
$systemPatterns = @('^trophy/trophy\d+\.trp$', '^changeinfo/changeinfo(?:_[^/]+)?\.xml$')
$blocked = @("about","playgo-chunk.dat","playgo-chunk.sha","playgo-manifest.xml","license.dat","license.info",
    "psreserved.dat","pubtoolinfo.dat","origin-deltaius.dat","pfs_image.dat",".digests",".entry_keys",
    ".entry_names",".general_digests",".metas","nptitle.dat")

function Is-SystemInput([string]$Path) {
    $parts = $Path.Split('/')
    foreach ($part in $parts) {
        if ($part -in $blocked) { return $false }
    }
    if ($parts.Count -eq 1) { return ($Path -in $systemFiles) }
    foreach ($pattern in $systemPatterns) {
        if ($Path -match $pattern) { return $true }
    }
    return $false
}

# The publisher generates disc maps from the final image layout.
$publisherImageFiles = @("sce_discmap.plt","sce_discmap_patch.plt")

function Copy-Image([string]$Source, [string]$Destination) {
    [void][IO.Directory]::CreateDirectory($Destination)
    Get-ChildItem -LiteralPath $Source -Force | Where-Object {
        $_.Name -ne "sce_sys" -and $_.Name -notin $publisherImageFiles
    } | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination $Destination -Recurse -Force
    }
}

function Copy-SystemLayer([string]$Source, [string]$Destination) {
    if (-not (Test-Path -LiteralPath $Source -PathType Container)) { return }
    foreach ($file in (Get-ChildItem -LiteralPath $Source -Recurse -File -Force)) {
        $relative = $file.FullName.Substring($Source.Length+1).Replace('\','/')
        if (-not (Is-SystemInput $relative)) { continue }
        $target = Join-Path $Destination $relative
        [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($target))
        Copy-Item -LiteralPath $file.FullName -Destination $target -Force
    }
}

function New-CleanDirectory([string]$Path) {
    if (Test-Path -LiteralPath $Path) {
        $previous = "$Path-anterior-$([Guid]::NewGuid().ToString('N'))"
        [IO.Directory]::Move($Path, $previous)
    }
    [void][IO.Directory]::CreateDirectory($Path)
}

function Write-DirectoryTree([Xml.XmlWriter]$Writer, [hashtable]$Tree) {
    foreach ($name in ($Tree.Keys | Sort-Object)) {
        $Writer.WriteStartElement("dir")
        $Writer.WriteAttributeString("targ_name",$name)
        Write-DirectoryTree $Writer $Tree[$name]
        $Writer.WriteEndElement()
    }
}

function Read-SfoIndex([byte[]]$Bytes) {
    if ([BitConverter]::ToUInt32($Bytes, 0) -ne 0x46535000) { throw "Cabecalho SFO invalido." }
    $keys = [BitConverter]::ToUInt32($Bytes, 8)
    $values = [BitConverter]::ToUInt32($Bytes, 12)
    $count = [BitConverter]::ToUInt32($Bytes, 16)
    $map = @{}
    for ($i = 0; $i -lt $count; $i++) {
        $entry = 20 + 16*$i
        $keyOffset = $keys + [BitConverter]::ToUInt16($Bytes, $entry)
        $end = [Array]::IndexOf($Bytes, [byte]0, [int]$keyOffset)
        if ($end -lt $keyOffset -or $end -ge $values) { throw "Chave SFO invalida." }
        $key = [Text.Encoding]::ASCII.GetString($Bytes, $keyOffset, $end - $keyOffset)
        $length = [BitConverter]::ToUInt32($Bytes, $entry+4)
        $capacity = [BitConverter]::ToUInt32($Bytes, $entry+8)
        $offset = $values + [BitConverter]::ToUInt32($Bytes, $entry+12)
        if ($length -gt $capacity -or $offset + $capacity -gt $Bytes.Length -or $offset % 4) { throw "Dado SFO fora do arquivo." }
        $map[$key] = [PSCustomObject]@{ Offset=$offset; Length=$length; Capacity=$capacity; Entry=$entry; Type=[BitConverter]::ToUInt16($Bytes, $entry+2) }
    }
    return $map
}


function Read-SfoText([byte[]]$Bytes, [hashtable]$Index, [string]$Key) {
    $field = $Index[$Key]
    if ($null -eq $field -or $field.Type -ne 0x0204 -or $field.Length -lt 2 -or
        $Bytes[$field.Offset+$field.Length-1] -ne 0) { throw "Campo SFO invalido: $Key" }
    return [Text.Encoding]::ASCII.GetString($Bytes,$field.Offset,($field.Length-1))
}

if (-not $StageOnly -and -not $OrbisPubCmd) {
    $local = Join-Path $root "tools/PS4-Fake-PKG-Tools-3.87-main/orbis-pub-cmd.exe"
    if (Test-Path -LiteralPath $local -PathType Leaf) {
        $OrbisPubCmd = $local
    } else {
        $OrbisPubCmd = (Get-Command orbis-pub-cmd.exe -CommandType Application | Select-Object -First 1).Source
    }
}
if (-not $StageOnly -and (Test-Path -LiteralPath $pkg)) { throw "O PKG de destino ja existe: $pkg" }
foreach ($needed in @("$full/Image0", "$full/Sc0/param.sfo", "$back/Image0/eboot.bin",
                      "$back/Sc0/param.sfo", "$afr/data/SLUS01279.BIN", "$afr/data/SLUS01279.TOC", $custom)) {
    if (-not (Test-Path -LiteralPath $needed)) { throw "Arquivo ou pasta ausente: $needed" }
}
$python = (Get-Command python.exe -CommandType Application | Select-Object -First 1).Source
& $python -B (Join-Path $root "work/scripts/normalize_pkg_png.py") $custom "$full/Sc0" "$full/Image0/sce_sys"
if ($LASTEXITCODE -ne 0) { throw "Validacao das artes de sistema falhou." }

New-CleanDirectory $image
New-CleanDirectory $tmp
$probe = Join-Path $tmp "write-probe"
[IO.File]::WriteAllBytes($probe,[byte[]]@(0))
[IO.File]::Delete($probe)
$sys = Join-Path $image "sce_sys"
Copy-Image "$full/Image0" $image
Copy-SystemLayer "$full/Image0/sce_sys" $sys
Copy-SystemLayer "$full/Sc0" $sys
Copy-Image "$back/Image0" $image
Copy-SystemLayer "$back/Image0/sce_sys" $sys
Copy-SystemLayer "$back/Sc0" $sys
Copy-Image $afr $image
Copy-SystemLayer $custom $sys

$config = Join-Path $image "config-title.txt"
$text = [IO.File]::ReadAllText($config,$utf8)
$externalPath = "(?m)^--replacement-texture-dir=/data/GoldHEN/AFR/CUSA59651/texreplace(?=\r?$)"
$replacement = [regex]::Matches($text,"(?m)^--replacement-texture-dir=.*$")
$replacementFolder = Join-Path $image "texreplace"
$replacementPngs = @(if (Test-Path -LiteralPath $replacementFolder -PathType Container) {
    Get-ChildItem -LiteralPath $replacementFolder -File -Filter "*.png"
})
if ($replacementPngs.Count) {
    if ($replacement.Count -ne 1 -or [regex]::Matches($text,$externalPath).Count -ne 1) {
        throw "Caminho AFR ausente ou invalido para a pasta texreplace."
    }
    [IO.File]::WriteAllText($config,([regex]::Replace($text,$externalPath,"--replacement-texture-dir=/xem_approot/texreplace")),$utf8)
} elseif ($replacement.Count) {
    throw "O config referencia texreplace, mas o pacote nao contem substituicoes."
}
if (Test-Path -LiteralPath "$sys/about") { throw "sce_sys/about deve ser criado pelo SDK." }

$sfo = Join-Path $sys "param.sfo"
$f = [IO.File]::ReadAllBytes("$full/Sc0/param.sfo")
$b = [IO.File]::ReadAllBytes($sfo)
$fi = Read-SfoIndex $f
$bi = Read-SfoIndex $b
foreach ($field in @($fi["SYSTEM_VER"], $bi["SYSTEM_VER"])) {
    if ($null -eq $field -or $field.Type -ne 0x0404 -or $field.Length -ne 4) { throw "SYSTEM_VER invalido." }
}
if ((Read-SfoText $f $fi "APP_VER") -cne "01.00") { throw "APP_VER do Fullgame deve ser 01.00 para pkg_ps4_app." }
if ((Read-SfoText $f $fi "CATEGORY") -ne "gd" -or (Read-SfoText $b $bi "CATEGORY") -ne "gp") {
    throw "Categorias de Fullgame e backport incompativeis."
}
if ((Read-SfoText $f $fi "CONTENT_ID") -cne (Read-SfoText $b $bi "CONTENT_ID")) {
    throw "CONTENT_ID difere entre Fullgame e backport."
}
# An application package uses the Fullgame APP_VER. Import only SYSTEM_VER from the patch.
[Array]::Copy($b,$bi["SYSTEM_VER"].Offset,$f,$fi["SYSTEM_VER"].Offset,$bi["SYSTEM_VER"].Length)
$versionField = $fi["VERSION"]
$versionBytes = $utf8.GetBytes("01.00" + [char]0)
if ($null -eq $versionField -or $versionField.Type -ne 0x0204 -or
    $versionField.Length -ne $versionBytes.Length) { throw "Slot VERSION invalido." }
[Array]::Clear($f,$versionField.Offset,$versionField.Capacity)
[Array]::Copy($versionBytes,0,$f,$versionField.Offset,$versionBytes.Length)
$remasterTitle = "Dino Crisis 2 - Remaster PT-BR"
$titleBytes = $utf8.GetBytes($remasterTitle + [char]0)
$titleKeys = @($fi.Keys | Where-Object { $_ -ceq "TITLE" -or $_ -cmatch "^TITLE_[0-9]{2}$" })
if ("TITLE" -notin $titleKeys) { throw "Campo TITLE ausente." }
foreach ($name in $titleKeys) {
    $field = $fi[$name]
    if ($field.Type -ne 0x0204 -or $titleBytes.Length -gt $field.Capacity) { throw "Slot SFO invalido: $name" }
    [Array]::Clear($f,$field.Offset,$field.Capacity)
    [Array]::Copy($titleBytes,0,$f,$field.Offset,$titleBytes.Length)
    [Array]::Copy([BitConverter]::GetBytes([uint32]$titleBytes.Length),0,$f,$field.Entry+4,4)
}
[IO.File]::WriteAllBytes($sfo,$f)
$finalSfo = [IO.File]::ReadAllBytes($sfo)
$finalIndex = Read-SfoIndex $finalSfo
if ((Read-SfoText $finalSfo $finalIndex "APP_VER") -cne "01.00") { throw "APP_VER final invalido para pkg_ps4_app." }
if ((Read-SfoText $finalSfo $finalIndex "VERSION") -cne "01.00") { throw "VERSION final invalido para pkg_ps4_app." }
foreach ($name in $titleKeys) {
    if ((Read-SfoText $finalSfo $finalIndex $name) -cne $remasterTitle) { throw "Titulo final divergente: $name" }
}
$content = Read-SfoText $finalSfo $finalIndex "CONTENT_ID"
if ($content.Length -ne 36 -or $content -cnotmatch '^[A-Z]{2}[0-9]{4}-CUSA59651_[0-9]{2}-[A-Z0-9]{16}$') {
    throw "CONTENT_ID final do CUSA59651 invalido: $content"
}
$originalKey = "$full/Image0/sce_sys/keystone"
if (-not (Test-Path -LiteralPath $originalKey)) { $originalKey = "$full/Sc0/keystone" }
Copy-Item -LiteralPath $originalKey -Destination "$sys/keystone" -Force
if ([Convert]::ToBase64String([IO.File]::ReadAllBytes($originalKey)) -cne
    [Convert]::ToBase64String([IO.File]::ReadAllBytes("$sys/keystone"))) {
    throw "Keystone original divergente."
}

foreach ($name in $publisherImageFiles) {
    if (Test-Path -LiteralPath (Join-Path $image $name)) { throw "Mapa de disco reservado ao SDK: $name" }
}

$tree = @{ sce_sys=@{} }
$entries = @(foreach ($file in (Get-ChildItem -LiteralPath $image -Recurse -File -Force | Sort-Object FullName)) {
    $path = $file.FullName.Substring($image.Length+1).Replace('\','/')
    if ($path.StartsWith("sce_sys/",[StringComparison]::OrdinalIgnoreCase) -and -not (Is-SystemInput $path.Substring(8))) {
        throw "Arquivo de sistema nao autorizado no staging: $path"
    }
    $parts = $path.Split('/')
    $branch = $tree
    for ($i = 0; $i -lt $parts.Length-1; $i++) {
        $part = $parts[$i]
        if (-not $branch.ContainsKey($part)) { $branch[$part] = @{} }
        $branch = $branch[$part]
    }
    [PSCustomObject]@{ Target=$path; Source=$file.FullName }
})

$xmlSettings = [Xml.XmlWriterSettings]::new()
$xmlSettings.Encoding = $utf8
$xmlSettings.Indent = $true
$xml = [Xml.XmlWriter]::Create($gp4, $xmlSettings)
try {
    $xml.WriteStartDocument()
    $xml.WriteStartElement("psproject")
    $xml.WriteAttributeString("fmt","gp4")
    $xml.WriteAttributeString("version","1000")
    $xml.WriteStartElement("volume")
    $xml.WriteElementString("volume_type","pkg_ps4_app")
    $xml.WriteElementString("volume_ts",[DateTime]::Now.ToString("yyyy-MM-dd HH:mm:ss"))
    $xml.WriteStartElement("package")
    $xml.WriteAttributeString("content_id",$content)
    $xml.WriteAttributeString("passcode",("0"*32))
    $xml.WriteAttributeString("app_type","full")
    $xml.WriteAttributeString("storage_type","digital50")
    $xml.WriteAttributeString("c_date",[DateTime]::Now.ToString("yyyy-MM-dd"))
    $xml.WriteEndElement()
    $xml.WriteStartElement("chunk_info")
    $xml.WriteAttributeString("chunk_count","1")
    $xml.WriteAttributeString("scenario_count","1")
    $xml.WriteStartElement("chunks")
    $xml.WriteStartElement("chunk")
    $xml.WriteAttributeString("id","0")
    $xml.WriteAttributeString("label","Chunk #0")
    $xml.WriteEndElement()
    $xml.WriteEndElement()
    $xml.WriteStartElement("scenarios")
    $xml.WriteAttributeString("default_id","0")
    $xml.WriteStartElement("scenario")
    $xml.WriteAttributeString("id","0")
    $xml.WriteAttributeString("type","sp")
    $xml.WriteAttributeString("initial_chunk_count","1")
    $xml.WriteAttributeString("label","Scenario #0")
    $xml.WriteString("0")
    $xml.WriteEndElement()
    $xml.WriteEndElement()
    $xml.WriteEndElement()
    $xml.WriteEndElement()
    $xml.WriteStartElement("files")
    $xml.WriteAttributeString("img_no","0")

    foreach ($entry in $entries) {
        $xml.WriteStartElement("file")
        $xml.WriteAttributeString("targ_path",$entry.Target)
        $xml.WriteAttributeString("orig_path",$entry.Source)
        $xml.WriteAttributeString("pfs_compression","enable")
        $xml.WriteEndElement()
    }
    $xml.WriteEndElement()
    $xml.WriteStartElement("rootdir")
    Write-DirectoryTree $xml $tree
    $xml.WriteEndElement()
    $xml.WriteEndElement()
    $xml.WriteEndDocument()
} finally {
    $xml.Dispose()
}
Write-Host "GP4: $gp4"
if (-not $StageOnly) {
    $compiled = Join-Path $stage ("compiled-" + [Guid]::NewGuid().ToString("N"))
    [void][IO.Directory]::CreateDirectory($compiled)
    & $OrbisPubCmd img_create --oformat pkg --tmp_path $tmp $gp4 $compiled
    if ($LASTEXITCODE -ne 0) { throw "orbis-pub-cmd retornou $LASTEXITCODE." }
    $products = @(Get-ChildItem -LiteralPath $compiled -File -Filter "*.pkg")
    if ($products.Count -ne 1) { throw "A compilacao nao gerou exatamente um PKG: $compiled" }
    [IO.File]::Move($products[0].FullName,$pkg)
    Write-Host "PKG: $pkg"
}
