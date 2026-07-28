import csv
import json
import time
from datetime import datetime, timezone
from urllib.parse import quote

import requests

SOURCES = [
    ("MSG official event instructions", "https://www.msg.com/events-tickets/new-york-knicks-madison-square-garden-june-2026/3B00644AE0098324"),
    ("ABC7 security plan and physical enhancements", "https://abc7ny.com/live-updates/knicks-spurs-nba-finals-2026-abc-7-schedule-odds-players-more/19206373/entry/19257570/"),
    ("FOX 5 NY security checkpoints and pedestrian channeling", "https://www.fox5ny.com/news/msg-lockdown-security-perimeter-announced-ahead-knicks-game-3-monday/"),
    ("NY1 secure zone and screening report", "https://ny1.com/nyc/all-boroughs/news/2026/06/08/security-madison-square-garden-trump-knicks-spurs-game-3-nba-finals"),
    ("Sports Illustrated five access points and security wall", "https://www.si.com/nba/finals/how-president-trump-attendance-nyc-buzz-reshaped-msg"),
    ("TickPick About page", "https://www.tickpick.com/about/"),
    ("TickPick BuyerTrust Guarantee", "https://www.tickpick.com/buyertrust-guarantee/"),
    ("TickPick security-perimeter post", "https://x.com/TickPick/status/2063979577211228389"),
    ("Reuters post-event report, syndicated by CNA", "https://www.channelnewsasia.com/sport/ticketholders-boo-trump-nba-finals-security-clogs-entry-madison-square-garden-6170196"),
    ("CBS New York post-event report", "https://www.cbsnews.com/newyork/news/nba-finals-new-york-knicks-san-antonio-spurs-president-trump/"),
    ("Darren Rovell rerouting account", "https://x.com/darrenrovell/status/2064104796424986761"),
    ("Nate Silver multi-block line report", "https://x.com/NateSilver538/status/2064107301036831169"),
    ("Christopher Robbins video", "https://x.com/ChristRobbins/status/2064109382434975855"),
    ("Mediaite compilation of contemporaneous posts", "https://www.mediaite.com/media/sports/trumps-knicks-game-excursion-causes-chaos-and-infuriates-fans-outside-madison-square-garden/"),
    ("Sports Business Journal postgame Adam Silver statement", "https://www.sportsbusinessjournal.com/Articles/2026/06/09/knicks-drop-game-3-as-president-trumps-arrival-causes-ingress-delays-at-msg/"),
    ("Darren Rovell 10 percent seated 90 minutes before tip", "https://x.com/darrenrovell/status/2064121542221406718"),
    ("ESPN / AP U.S. Open security-delay precedent", "https://www.espn.com/tennis/story/_/id/46189259/us-open-fans-stuck-line-trump-attendance-causes-delay"),
    ("IBTimes UK security-plan corroboration", "https://www.ibtimes.co.uk/nyc-knicks-nba-finals-security-1801519"),
    ("The Spun contemporaneous 90-minute wait report", "https://thespun.com/nba/photos-show-massive-lines-problem-outside-madison-square-garden-for-game-3"),
]

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (compatible; evidence-preservation/1.0)",
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
})


def latest_snapshot(url: str):
    try:
        response = SESSION.get(
            "https://archive.org/wayback/available",
            params={"url": url, "timestamp": datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")},
            timeout=60,
        )
        response.raise_for_status()
        data = response.json()
        closest = data.get("archived_snapshots", {}).get("closest", {})
        if closest.get("available") and closest.get("url"):
            archive_url = closest["url"]
            if archive_url.startswith("http://"):
                archive_url = "https://" + archive_url[len("http://"):]
            return {
                "archive_url": archive_url,
                "timestamp": closest.get("timestamp", ""),
                "snapshot_status": closest.get("status", ""),
            }
    except Exception as exc:
        return {"availability_error": f"{type(exc).__name__}: {exc}"}
    return {}


def parse_archive_location(response):
    candidates = [
        response.headers.get("Content-Location"),
        response.headers.get("Location"),
        response.url,
    ]
    for value in candidates:
        if not value:
            continue
        if value.startswith("/web/"):
            return "https://web.archive.org" + value
        if "web.archive.org/web/" in value:
            return value.replace("http://web.archive.org", "https://web.archive.org")
    try:
        payload = response.json()
        timestamp = str(payload.get("timestamp") or payload.get("capture_timestamp") or "")
        original = payload.get("original_url") or payload.get("url")
        if timestamp and original:
            return f"https://web.archive.org/web/{timestamp}/{original}"
    except Exception:
        pass
    return ""


def save_once(url: str):
    save_url = "https://web.archive.org/save/" + url
    response = SESSION.get(save_url, allow_redirects=False, timeout=180)
    return response, parse_archive_location(response)


def archive_source(name: str, url: str):
    before = latest_snapshot(url)
    attempts = []
    archive_url = ""
    fallback_url = ""

    targets = [url]
    if url.startswith("https://x.com/"):
        fallback_url = url.replace("https://x.com/", "https://twitter.com/", 1)
        targets.append(fallback_url)

    for target in targets:
        for attempt in range(1, 4):
            try:
                response, candidate = save_once(target)
                attempts.append({
                    "target": target,
                    "attempt": attempt,
                    "status_code": response.status_code,
                    "content_location": response.headers.get("Content-Location", ""),
                    "location": response.headers.get("Location", ""),
                    "wayback_error": response.headers.get("X-Archive-Wayback-Runtime-Error", ""),
                    "candidate": candidate,
                })
                if candidate:
                    archive_url = candidate
                    break
                if response.status_code in (200, 201, 202, 302):
                    time.sleep(12)
                    latest = latest_snapshot(target)
                    archive_url = latest.get("archive_url", "")
                    if archive_url:
                        break
                if response.status_code == 429:
                    time.sleep(45 * attempt)
                else:
                    time.sleep(15 * attempt)
            except Exception as exc:
                attempts.append({"target": target, "attempt": attempt, "error": f"{type(exc).__name__}: {exc}"})
                time.sleep(15 * attempt)
        if archive_url:
            break

    # Give the capture queue time to publish, then query the public availability API.
    after = {}
    for wait_seconds in (8, 20, 40):
        time.sleep(wait_seconds)
        after = latest_snapshot(targets[-1] if archive_url and fallback_url and "twitter.com" in archive_url else url)
        if after.get("archive_url"):
            if not archive_url or after.get("timestamp", "") >= before.get("timestamp", ""):
                archive_url = after["archive_url"]
            break

    return {
        "name": name,
        "live_url": url,
        "fallback_url_attempted": fallback_url,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "archive_url": archive_url,
        "archive_timestamp": after.get("timestamp", ""),
        "before_snapshot": before,
        "after_snapshot": after,
        "attempts": attempts,
        "success": bool(archive_url),
    }


def main():
    results = []
    for index, (name, url) in enumerate(SOURCES, start=1):
        print(f"[{index}/{len(SOURCES)}] Saving {name}: {url}", flush=True)
        result = archive_source(name, url)
        print(json.dumps({"name": name, "success": result["success"], "archive_url": result["archive_url"], "attempts": result["attempts"]}, ensure_ascii=False), flush=True)
        results.append(result)
        with open("archive_results.json", "w", encoding="utf-8") as handle:
            json.dump(results, handle, indent=2, ensure_ascii=False)
        time.sleep(10)

    with open("archive_results.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["name", "live_url", "archive_url", "archive_timestamp", "captured_at_utc", "success", "fallback_url_attempted"])
        writer.writeheader()
        for result in results:
            writer.writerow({key: result.get(key, "") for key in writer.fieldnames})

    with open("archive_results.md", "w", encoding="utf-8") as handle:
        handle.write("# Wayback Preservation Results\n\n")
        handle.write(f"Run completed: {datetime.now(timezone.utc).isoformat()}\n\n")
        for idx, result in enumerate(results, start=1):
            status = "CAPTURED" if result["success"] else "FAILED"
            handle.write(f"{idx}. **{result['name']}** - {status}\n")
            handle.write(f"   - Live: {result['live_url']}\n")
            handle.write(f"   - Archive: {result['archive_url'] or 'No permanent URL returned'}\n")
            if result["fallback_url_attempted"]:
                handle.write(f"   - X/Twitter fallback attempted: {result['fallback_url_attempted']}\n")
            handle.write("\n")


if __name__ == "__main__":
    main()
