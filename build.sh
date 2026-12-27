#!/bin/sh
# Amir Live (الأميري لايف) APK build script
set -e
SDK="${1:-/tmp/opencode/sdk}"
cd "$(dirname "$0")"
python3 tools/build_catalog.py
python3 tools/make_icon.py
python3 tools/build_apk.py --sdk "$SDK"
cp -f out/amirilive.apk ./amirilive.apk
echo "==> amirilive.apk"
