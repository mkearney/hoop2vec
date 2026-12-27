#!/bin/bash
# Boots an iPhone simulator, opens the pages in plan.txt, and scrolls them. Pictures, a video, and layer positions land in /tmp/out.
set -ux
mkdir -p /tmp/out && cp plan.txt /tmp/plan.txt
{ sw_vers; xcodebuild -version; xcrun simctl list runtimes; xcrun simctl list devicetypes | grep iPhone; } > /tmp/out/machine.txt 2>&1
cat /tmp/out/machine.txt
rt=$(xcrun simctl list runtimes -j | WANT="${WANT:-}" python3 -c 'import json, os, re, sys; r = [x for x in json.load(sys.stdin)["runtimes"] if x.get("isAvailable") and re.search(r"iOS-[0-9]+-[0-9]+$", x["identifier"]) and x["version"].startswith(os.environ["WANT"])]; print(max(r, key=lambda x: [int(n) for n in x["version"].split(".")])["identifier"])')
for kind in "iPhone 15 Pro" "iPhone 16" "iPhone 17"; do udid=$(xcrun simctl create pin "$kind" "$rt") && break; done
echo "$rt $kind $udid" | tee /tmp/out/device.txt
xcrun simctl boot "$udid" &
(HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_INSTALL_CLEANUP=1 brew install xcodegen > /tmp/brew.log 2>&1 || cat /tmp/brew.log)
xcodegen generate || exit 1
xcodebuild build-for-testing -project Pin.xcodeproj -scheme Pin -destination "id=$udid" -derivedDataPath /tmp/dd -quiet 2>&1 | tail -40
xcrun simctl bootstatus "$udid" -b
python3 serve.py > /tmp/out/ports.txt 2>&1 & serve=$!
xcrun simctl io "$udid" recordVideo --codec=h264 --force /tmp/out/all.mp4 & video=$!
xcodebuild test-without-building -project Pin.xcodeproj -scheme Pin -destination "id=$udid" -derivedDataPath /tmp/dd 2>&1 | tee /tmp/out/test.log | grep -E "MARK|error|failed|passed|Failure"
kill -INT $video; wait $video
kill $serve
ls -la /tmp/out
