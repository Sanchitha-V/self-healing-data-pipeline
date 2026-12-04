# Export every slide of a deck to PNG with PowerPoint (for visual checks).
#   powershell -ExecutionPolicy Bypass -File scripts\review3\render.ps1 -Deck docs\Review_3.pptx -OutDir out\slides
param([string]$Deck, [string]$OutDir, [int]$Width = 1600)
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force $OutDir | Out-Null
Get-ChildItem $OutDir -Filter *.png | Remove-Item -Force
$app = New-Object -ComObject PowerPoint.Application
try {
  $pres = $app.Presentations.Open((Resolve-Path $Deck).Path, $true, $false, $false)
  $h = [int]($Width * $pres.PageSetup.SlideHeight / $pres.PageSetup.SlideWidth)
  $i = 0
  foreach ($s in $pres.Slides) { $i++; $s.Export((Join-Path (Resolve-Path $OutDir).Path ("s{0:D2}.png" -f $i)), "PNG", $Width, $h) }
  "{0} slides" -f $i
  $pres.Close()
} finally { $app.Quit(); [System.Runtime.InteropServices.Marshal]::ReleaseComObject($app) | Out-Null }


