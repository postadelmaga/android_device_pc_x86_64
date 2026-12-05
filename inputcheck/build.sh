#!/bin/sh
# Builds InputCheck.apk with the Android SDK's command-line tools (aapt2, d8, zipalign, apksigner) and javac.
# InputCheck shows what an ordinary app sees of keyboards: the configuration, InputDevice and /proc/bus/input/devices.
set -e
JAR=${ANDROID_JAR:-$ANDROID_HOME/platforms/android-36/android.jar}
rm -rf build && mkdir -p build/classes build/dex
aapt2 link -o build/base.apk --manifest AndroidManifest.xml -I "$JAR"
mkdir -p build/src/org/pcb/inputcheck && cp Main.java build/src/org/pcb/inputcheck/
javac -source 11 -target 11 -classpath "$JAR" -d build/classes build/src/org/pcb/inputcheck/Main.java
d8 --lib "$JAR" --release --min-api 29 --output build/dex build/classes/org/pcb/inputcheck/*.class
(cd build/dex && zip -q ../base.apk classes.dex)
zipalign -f 4 build/base.apk build/aligned.apk
[ -f test.jks ] || keytool -genkeypair -keystore test.jks -storepass testtest -keypass testtest -alias t \
    -keyalg RSA -keysize 2048 -validity 3650 -dname CN=InputCheck
apksigner sign --ks test.jks --ks-pass pass:testtest --out InputCheck.apk build/aligned.apk
echo InputCheck.apk
