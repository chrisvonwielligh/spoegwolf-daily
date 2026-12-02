from .config import CFG, SHOWS, QUICKET_EVENTS, ITICKETS_EVENTS
from .data_sources.plankton import get_event_summary
from .snapshot_store import save_snapshot, load_snapshots
from .data_sources.quicket import summarize_event as quicket_summarize  # <-- add
from .data_sources.itickets import fetch_itickets_csv_via_curl, summarize_itickets_total
import os

from datetime import datetime
import pytz

def _norm(s: str) -> str:
    return (s or "").strip().lower()

def _sum_by_names(ticket_info, wanted_names):
    wanted = {_norm(n) for n in (wanted_names or [])}
    total = 0
    for t in (ticket_info or []):
        name = _norm(t.get("ticketName"))
        if name in wanted:
            total += int(t.get("ticketsIssued") or 0)
    return total

def run():
    tz = pytz.timezone(CFG["TZ"])
    today_str = datetime.now(tz).date().isoformat()

    # --- PLANKTON (unchanged) ---
    for show in SHOWS:
        js = get_event_summary(show["event_guid"])
        tinfo = js.get("TicketInfo", [])
        groups = show.get("groups", {})
        ga   = _sum_by_names(tinfo, groups.get("GA (Adults)"))
        kids = _sum_by_names(tinfo, groups.get("Kids Tickets"))
        goue = _sum_by_names(tinfo, groups.get("Goue Kraal"))
        total_included = ga + kids + goue

        changed = save_snapshot(show["event_guid"], today_str, total_included)
        print(f"[snapshot][plankton] {show['name']} {today_str} = {total_included} ({'saved' if changed else 'unchanged'})")

    # --- QUICKET (new) ---
    for ev in QUICKET_EVENTS:
        ev_id = ev["id"]
        name = ev["name"]
        groups = ev.get("groups", {})
        sums = quicket_summarize(ev_id, groups)
        total_included = int(sums["total"])  # Adults + Kids

        key = f"quicket:{ev_id}"
        changed = save_snapshot(key, today_str, total_included)
        print(f"[snapshot][quicket] {name} {today_str} = {total_included} ({'saved' if changed else 'unchanged'})")

    # --- ITICKETS (new) ---
    for ev in ITICKETS_EVENTS:
        eid = str(ev["eid"])
        name = ev["name"]
        url = os.getenv(ev["feed_url_env"], "")
        if not url:
            raise RuntimeError(f"Missing env var for iTickets feed URL: {ev['feed_url_env']}")

        key = f"itickets:{eid}"
        try:
            rows = fetch_itickets_csv_via_curl(url)
        except Exception as e:
            print(f"::warning::[snapshot][itickets] {name}: feed failed, not saved: {e}")
            continue
        sums = summarize_itickets_total(rows)
        total_included = int(sums["total_sold"])

        # Sanity check: sales only drop a little (voids/refunds). A big drop means a bad feed.
        snaps = load_snapshots(key)
        prev = snaps[max(snaps)] if snaps else None
        if prev and prev >= 20 and total_included < 0.8 * prev:
            print(f"::warning::[snapshot][itickets] {name}: {total_included} vs previous {prev}, looks wrong, not saved")
            continue

        changed = save_snapshot(key, today_str, total_included)
        print(f"[snapshot][itickets] {name} {today_str} = {total_included} ({'saved' if changed else 'unchanged'})")

    return 0

if __name__ == "__main__":
    raise SystemExit(run())