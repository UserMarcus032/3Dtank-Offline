$ErrorActionPreference='Stop'
$jdk=(Get-ChildItem 'C:/Program Files/Java/jdk*' | Select-Object -First 1).FullName+'/bin'
if (!$env:BUILD_PASS) { throw "Set BUILD_PASS first" }
& "$jdk/javac.exe" -cp apksig.jar Sign.java
& "$jdk/java.exe" -cp ".;apksig.jar" Sign Offline-Alpha13-ARM.apk





