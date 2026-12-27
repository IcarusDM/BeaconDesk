# Source for a later build the owner approves. Do not run it without that approval.
$ErrorActionPreference='Stop'
$sdk='D:\BeaconDeskBuild'
$toolDir="$sdk\android-15"
$platform="$sdk\android-35\android.jar"
$build="$PSScriptRoot\build"
$classes="$build\classes"
$apk="$build\BeaconDesk-Beacon.apk"
# The existing local signing key. This script never creates or prints it.
$signingKey="$env:LOCALAPPDATA\BeaconDesk\receiver-debug.jks"
if (!(Test-Path $signingKey)) { throw 'The local signing key is missing' }
if (Test-Path $classes) { Remove-Item -Recurse -Force $classes }
New-Item -ItemType Directory -Force -Path $classes | Out-Null
function Invoke-AndroidBuild {
    param([string]$Tool, [string[]]$Options)
    & $Tool @Options
    if ($LASTEXITCODE -ne 0) { throw "$Tool failed" }
}
$sources=@(Get-ChildItem -Path $PSScriptRoot -Filter *.java | ForEach-Object { $_.FullName })
Invoke-AndroidBuild javac (@('-encoding','UTF-8','-source','8','-target','8','-bootclasspath',($platform+';'+$toolDir+'\core-lambda-stubs.jar'),'-d',$classes)+$sources)
Invoke-AndroidBuild jar @('cf',"$build\beacon.jar",'-C',$classes,'.')
Invoke-AndroidBuild "$toolDir\d8.bat" @('--min-api','28','--lib',$platform,'--output',$build,"$build\beacon.jar")
Invoke-AndroidBuild "$toolDir\aapt2.exe" @('link','-I',$platform,'--manifest',"$PSScriptRoot\AndroidManifest.xml",'-o',"$build\linked.apk")
Invoke-AndroidBuild jar @('uf',"$build\linked.apk",'-C',$build,'classes.dex')
Invoke-AndroidBuild "$toolDir\zipalign.exe" @('-f','4',"$build\linked.apk","$build\aligned.apk")
Invoke-AndroidBuild "$toolDir\apksigner.bat" @('sign','--ks',$signingKey,'--ks-pass','pass:android','--out',$apk,"$build\aligned.apk")
Invoke-AndroidBuild "$toolDir\apksigner.bat" @('verify','--verbose',$apk)
