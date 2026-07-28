import csv
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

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

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; evidence-preservation/1.0)",
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
}


def availability(url):
    try:
        r = requests.get(
            "https://archive.org/wayback/available",
            params={"url": url, "timestamp": datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")},
            headers=HEADERS,
            timeout=45,
        )
        r.raise_for_status()
        closest = r.json().get("archived_snapshots", {}).get("closest", {})
        if closest.get("available") and closest.get("url"):
            archive_url = closest["url"].replace("http://web.archive.org", "https://web.archive.org")
            return archive_url, closest.get("timestamp", ""), closest.get("status", "")
    except Exception as exc:
        return "", "", f"availability error: {type(exc).__name__}: {exc}"
    return "", "", "no available snapshot returned"


def candidate_from_response(r):
    for value in (r.headers.get("Content-Location"), r.headers.get("Location"), r.url):
        if not value:
            continue
        if value.startswith("/web/"):
            return "https://web.archive.org" + value
        if "web.archive.org/web/" in value:
            return value.replace("http://web.archive.org", "https://web.archive.org")
    try:
        payload = r.json()
        ts = str(payload.get("timestamp") or payload.get("capture_timestamp") or "")
        original = payload.get("original_url") or payload.get("url")
        if ts and original:
            return f"https://web.archive.org/web/{ts}/{original}"
    except Exception:
        pass
    return ""


def save_target(target):
    attempts = []
    for attempt in (1, 2):
        try:
            r = requests.get(
                "https://web.archive.org/save/" + target,
                headers=HEADERS,
                allow_redirects=False,
                timeout=180,
            )
            candidate = candidate_from_response(r)
            attempts.append({
                "attempt": attempt,
                "target": target,
                "status_code": r.status_code,
                "content_location": r.headers.get("Content-Location", ""),
                "location": r.headers.get("Location", ""),
                "wayback_error": r.headers.get("X-Archive-Wayback-Runtime-Error", ""),
                "candidate": candidate,
            })
            if candidate:
                return candidate, attempts
            if r.status_code == 429:
                time.sleep(30 * attempt)
            else:
                time.sleep(12 * attempt)
        except Exception as exc:
            attempts.append({"attempt": attempt, "target": target, "error": f"{type(exc).__name__}: {exc}"})
            time.sleep(12 * attempt)
    return "", attempts


def preserve(item):
    index, name, url = item
    before_url, before_ts, before_note = availability(url)
    archive_url, attempts = save_target(url)
    used_target = url

    fallback = ""
    if not archive_url and url.startswith("https://x.com/"):
        fallback = url.replace("https://x.com/", "https://twitter.com/", 1)
        archive_url, fallback_attempts = save_target(fallback)
        attempts.extend(fallback_attempts)
        used_target = fallback

    # Allow the capture to become queryable, then prefer the newest available permanent URL.
    time.sleep(25)
    after_url, after_ts, after_note = availability(used_target)
    if after_url and (not archive_url or after_ts >= before_ts):
        archive_url = after_url

    return {
        "index": index,
        "name": name,
        "live_url": url,
        "fallback_url_attempted": fallback,
        "used_target": used_target,
        "archive_url": archive_url,
        "archive_timestamp": after_ts,
        "before_archive_url": before_url,
        "before_timestamp": before_ts,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "success": bool(archive_url),
        "availability_note": after_note or before_note,
        "attempts": attempts,
    }


def write_results(results):
    results = sorted(results, key=lambda x: x["index"])
    with open("archive_results.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    with open("archive_results.csv", "w", newline="", encoding="utf-8") as f:
        fields = ["index", "name", "live_url", "archive_url", "archive_timestamp", "captured_at_utc", "success", "fallback_url_attempted"]
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in results:
            writer.writerow({k: row.get(k, "") for k in fields})
    with open("archive_results.md", "w", encoding="utf-8") as f:
        f.write("# Wayback Preservation Results\n\n")
        f.write(f"Run completed: {datetime.now(timezone.utc).isoformat()}\n\n")
        for row in results:
            status = "CAPTURED" if row["success"] else "FAILED"
            f.write(f"{row['index']}. **{row['name']}** - {status}\n")
            f.write(f"   - Live: {row['live_url']}\n")
            f.write(f"   - Archive: {row['archive_url'] or 'No permanent URL returned'}\n")
            if row["fallback_url_attempted"]:
                f.write(f"   - X/Twitter fallback attempted: {row['fallback_url_attempted']}\n")
            f.write("\n")


def main():
    items = [(idx, name, url) for idx, (name, url) in enumerate(SOURCES, start=1)]
    results = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(preserve, item): item for item in items}
        for future in as_completed(futures):
            item = futures[future]
            try:
                result = future.result()
            except Exception as exc:
                idx, name, url = item
                result = {
                    "index": idx,
                    "name": name,
                    "live_url": url,
                    "archive_url": "",
                    "archive_timestamp": "",
                    "captured_at_utc": datetime.now(timezone.utc).isoformat(),
                    "success": False,
                    "fallback_url_attempted": "",
                    "error": f"{type(exc).__name__}: {exc}",
                    "attempts": [],
                }
            results.append(result)
            print(json.dumps({"index": result["index"], "name": result["name"], "success": result["success"], "archive_url": result["archive_url"], "attempts": result.get("attempts", [])}, ensure_ascii=False), flush=True)
            write_results(results)
    write_results(results)


if __name__ == "__main__":
    main()
