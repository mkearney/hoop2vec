#!/bin/bash
# run.sh setup          builds the test and boots an iPhone (WANT: its iOS version)
# run.sh go PLAN        opens and scrolls the pages in PLAN; pictures, a video, and layer positions land in /tmp/out
set -u
mkdir -p /tmp/out
if [ "$1" = setup ]; then
  { sw_vers; xcodebuild -version; xcrun simctl list runtimes; } > /tmp/out/machine.txt 2>&1
  rt=$(xcrun simctl list runtimes -j | WANT="${WANT:-}" python3 -c 'import json, os, re, sys; r = [x for x in json.load(sys.stdin)["runtimes"] if x.get("isAvailable") and re.search(r"iOS-[0-9]+-[0-9]+$", x["identifier"]) and x["version"].startswith(os.environ["WANT"])]; print(max(r, key=lambda x: [int(n) for n in x["version"].split(".")])["identifier"])')
  udid=$(xcrun simctl create pin "iPhone 15 Pro" "$rt") || exit 1
  echo "$udid" > /tmp/udid; echo "$rt $udid" | tee /tmp/out/device.txt
  xcrun simctl boot "$udid" &
  python3 serve.py > /tmp/out/ports.txt 2>&1 &
  time xcodebuild build-for-testing -project Pin.xcodeproj -scheme Pin -destination "id=$udid" -derivedDataPath /tmp/dd -quiet 2>&1 | tail -40
  time xcrun simctl bootstatus "$udid" -b
  exit 0
fi
udid=$(cat /tmp/udid); cp "$2" /tmp/plan.txt; tag=$(basename "$2" .txt)
curl -s -o /dev/null -m 5 http://localhost:9000/ || { python3 serve.py > /tmp/out/ports.txt 2>&1 & sleep 1; }
xcrun simctl io "$udid" recordVideo --codec=h264 --force "/tmp/out/$tag.mp4" > /dev/null 2>&1 & video=$!
time xcodebuild test-without-building -project Pin.xcodeproj -scheme Pin -destination "id=$udid" -derivedDataPath /tmp/dd 2>&1 | tee "/tmp/out/$tag.log.txt" | grep -E "MARK|error|failed|passed|Failure|Exiting"
kill -INT $video; wait $video
ls /tmp/out | tr '\n' ' '
