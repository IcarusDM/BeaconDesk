$ErrorActionPreference='Stop'
$build='D:\BeaconDeskBuild'
$toolDir="$build\android-15"
$platform="$build\android-35\android.jar"
# Use checkout-local outputs when two developers share the installed SDK and signing key.
$build="$PSScriptRoot\build"
$classes="$build\receiver-classes"
$signingKey="$env:LOCALAPPDATA\BeaconDesk\receiver-debug.jks"
$apk="$PSScriptRoot\BeaconDesk-Receiver.apk"
New-Item -ItemType Directory -Force -Path $classes | Out-Null
function Invoke-AndroidBuild {
    param([string]$Tool, [string[]]$Options)
    & $Tool @Options
    if ($LASTEXITCODE -ne 0) { throw "$Tool failed" }
}
Invoke-AndroidBuild javac @('-encoding','UTF-8','-source','8','-target','8','-bootclasspath',($platform+';'+$toolDir+'\core-lambda-stubs.jar'),'-d',$classes,"$PSScriptRoot\ReceiverActivity.java","$PSScriptRoot\RangingService.java","$PSScriptRoot\RemoteIdService.java","$PSScriptRoot\RemoteId.java","$PSScriptRoot\RadioStats.java","$PSScriptRoot\PairActivity.java","$PSScriptRoot\LinkAuth.java","$PSScriptRoot\WalkGuide.java","$PSScriptRoot\WalkView.java","$PSScriptRoot\ServerSnap.java")
Invoke-AndroidBuild jar @('cf',"$build\receiver.jar",'-C',$classes,'.')
Invoke-AndroidBuild "$toolDir\d8.bat" @('--min-api','31','--lib',$platform,'--output',$build,"$build\receiver.jar")
Invoke-AndroidBuild "$toolDir\aapt2.exe" @('link','-I',$platform,'--manifest',"$PSScriptRoot\AndroidManifest.xml",'-o',"$build\linked.apk")
Invoke-AndroidBuild jar @('uf',"$build\linked.apk",'-C',$build,'classes.dex')
Invoke-AndroidBuild "$toolDir\zipalign.exe" @('-f','4',"$build\linked.apk","$build\aligned.apk")
if (!(Test-Path $signingKey)) {
    Invoke-AndroidBuild keytool @('-genkeypair','-alias','receiver','-keyalg','RSA','-keysize','2048','-keystore',$signingKey,'-validity','3650','-storepass','android','-keypass','android','-dname','CN=BeaconDesk Local Debug')
}
Invoke-AndroidBuild "$toolDir\apksigner.bat" @('sign','--ks',$signingKey,'--ks-pass','pass:android','--out',$apk,"$build\aligned.apk")
Invoke-AndroidBuild "$toolDir\apksigner.bat" @('verify','--verbose',$apk)
