#!/home/sohcato/.local/share/waybar-agenda/venv/bin/python
"""Waybar module: today's date, with today's Google Calendar events as a timeline.

Calendar sources: one secret iCal URL per line in ~/.config/waybar/gcal-urls,
optionally followed by a hex color, e.g.  https://...basic.ics #a6e3a1
(lines starting with # are ignored). Feeds are cached for CACHE_MAX_AGE seconds.

    agenda.py          -> print waybar JSON (date + agenda tooltip)
    agenda.py popup    -> toggle the agenda popup window (agenda-popup.py)
    agenda.py render N -> print the agenda N days from today as JSON, for the popup
    agenda.py watch    -> (internal) close the popup on the next workspace switch
    agenda.py refresh  -> drop the cache so the next run refetches
"""
import html
import json
import re
import subprocess
import sys
import textwrap
import time
import urllib.request
from datetime import date, datetime, timedelta
from hashlib import sha256
from pathlib import Path

import icalendar
import recurring_ical_events

URLS_FILE = Path.home() / ".config/waybar/gcal-urls"
CACHE_DIR = Path.home() / ".cache/waybar-agenda"
CACHE_MAX_AGE = 10 * 60
POPUP = Path(__file__).with_name("agenda-popup.py")  # the GTK popup window

LAVENDER = "#b4befe"
DIM = "#6c7086"
RED = "#f38ba8"
HEX_COLOR = re.compile(r"#[0-9a-fA-F]{6}")
SLOT = 30  # minutes per timeline row
WIDTH = 56  # characters per line; text wraps to fit, and the popup window is this wide


def read_calendars():
    """Return [(url, color)] from URLS_FILE; color defaults to lavender."""
    if not URLS_FILE.exists():
        return []
    calendars = []
    for line in URLS_FILE.read_text().splitlines():
        parts = line.split()
        if not parts or parts[0].startswith("#"):
            continue
        color = parts[1] if len(parts) > 1 and HEX_COLOR.fullmatch(parts[1]) else LAVENDER
        calendars.append((parts[0], color))
    return calendars


def fetch(url):
    """Return the feed's bytes, from cache if fresh; fall back to stale cache on errors."""
    cache = CACHE_DIR / (sha256(url.encode()).hexdigest()[:16] + ".ics")
    if cache.exists() and time.time() - cache.stat().st_mtime < CACHE_MAX_AGE:
        return cache.read_bytes()
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = resp.read()
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(data)
        return data
    except OSError:
        return cache.read_bytes() if cache.exists() else None


def is_going(event, me):
    """False if I'm listed as a guest but haven't answered "Going" (PARTSTAT=ACCEPTED).

    `me` is the calendar owner's email. Google names a primary calendar's feed after
    the owner's email (X-WR-CALNAME), so that's where it comes from. Events with no
    guest list, or where I'm not listed, always count as going.
    """
    if not me:
        return True
    attendees = event.get("ATTENDEE", [])
    if not isinstance(attendees, list):
        attendees = [attendees]
    for attendee in attendees:
        if str(attendee).lower().removeprefix("mailto:") == me:
            return attendee.params.get("PARTSTAT", "NEEDS-ACTION").upper() == "ACCEPTED"
    return True


def todays_events(today):
    all_day, timed, errors = [], [], 0
    for url, color in read_calendars():
        data = fetch(url)
        if data is None:
            errors += 1
            continue
        cal = icalendar.Calendar.from_ical(data)
        calname = str(cal.get("X-WR-CALNAME", "")).strip().lower()
        me = calname if "@" in calname else None
        for ev in recurring_ical_events.of(cal).at(today):
            if not is_going(ev, me):
                continue
            title = str(ev.get("SUMMARY", "(no title)"))
            start = ev.decoded("DTSTART")
            if isinstance(start, datetime):
                if start.tzinfo:
                    start = start.astimezone()  # convert to local time
                end = ev.decoded("DTEND") if "DTEND" in ev else start
                if isinstance(end, datetime) and end.tzinfo:
                    end = end.astimezone()
                timed.append((start, end, title, color))
            else:
                all_day.append((title, color))
    return sorted(all_day), timed, errors


def minute_of_day(t, today):
    """Minutes since local midnight, clamped to today (for events crossing midnight)."""
    if t.date() < today:
        return 0
    if t.date() > today:
        return 24 * 60
    return t.hour * 60 + t.minute


def row_label(r):
    """'9 AM' on the hour; half-hour rows are unlabeled."""
    if r % 60:
        return ""
    h12 = (r // 60) % 12 or 12
    return f"{h12} {'AM' if r < 720 else 'PM'}"


def timeline(timed, today, now):
    """Render timed events as a vertical timeline, one row per SLOT minutes.

    Empty stretches between events collapse into a single dotted line. The row
    right after each busy stretch is kept so its label shows when the stretch ends.
    """
    row_of = lambda m: m // SLOT * SLOT
    events = []  # (start_min, end_min, title, color)
    for start, end, title, color in timed:
        s = minute_of_day(start, today)
        e = max(minute_of_day(end, today), s + 1)  # keep zero-length events visible
        events.append((s, e, title, color))
    events.sort(key=lambda ev: ev[0])

    # Overlapping events go side by side: give each the first free lane. Back-to-back
    # events also get different lanes, so they don't merge into one solid bar.
    lanes, lane_ends = [], []
    for s, e, *_ in events:
        for i, lane_end in enumerate(lane_ends):
            if lane_end < s:
                lane_ends[i] = e
                lanes.append(i)
                break
        else:
            lanes.append(len(lane_ends))
            lane_ends.append(e)

    # Which rows to draw: every row an event touches (starting from its hour's row),
    # plus the end of each busy stretch.
    keep = set()
    busy_until = None
    for s, e, *_ in events:
        if busy_until is not None and s > busy_until:
            keep.add(row_of(busy_until))
        keep.update(range(s // 60 * 60, e, SLOT))  # from the top of the start hour, for its label
        busy_until = e if busy_until is None else max(busy_until, e)
    keep.add(row_of(busy_until))

    # Each title starts on the middle row of its bar (upper middle if the bar is an
    # even number of rows; Pango can't offset text by half a line without
    # stretching that line and breaking the bar). Long titles wrap onto the rows
    # below, which are kept even if the event has ended by then.
    title_width = WIDTH - (9 + 3 * len(lane_ends))  # minus label, axis and bar columns
    titles = {}
    for s, e, title, _ in events:
        n_rows = (row_of(e - 1) - row_of(s)) // SLOT + 1
        middle = row_of(s) + (n_rows - 1) // 2 * SLOT
        for i, line in enumerate(textwrap.wrap(title, title_width) or [""]):
            titles.setdefault(middle + i * SLOT, []).append(html.escape(line))
    keep.update(titles)

    now_min = now.hour * 60 + now.minute if now else -SLOT  # no "now" marker on other days
    lines, in_gap = [], False
    for r in range(min(keep), max(keep) + SLOT, SLOT):
        if r not in keep:
            if not in_gap:
                lines.append(f"      <span color='{DIM}'>┆</span>")
                in_gap = True
            if row_of(now_min) == r:  # now falls inside the collapsed gap
                lines[-1] = f"      <span color='{RED}'>▶</span>"
            continue
        in_gap = False
        axis = f"<span color='{RED}'>▶</span>" if r == row_of(now_min) else ("┤" if r % 60 == 0 else "│")
        cells = ["  "] * len(lane_ends)
        for (s, e, _, color), lane in zip(events, lanes):
            top = s < r + SLOT // 2 and e > r            # covers first half of the slot
            bottom = s < r + SLOT and e > r + SLOT // 2  # covers second half
            if top or bottom:
                char = "█" if top and bottom else ("▀" if top else "▄")
                cells[lane] = f"<span color='{color}'>{char * 2}</span>"
        label = f"<span color='{DIM}'>{row_label(r):>5}</span>"
        lines.append(f"{label} {axis} {' '.join(cells)}  {'  ·  '.join(titles.get(r, []))}".rstrip())
    return lines


def relative_day(offset):
    if offset == 0:
        return "today"
    if abs(offset) == 1:
        return "tomorrow" if offset > 0 else "yesterday"
    return f"in {offset} days" if offset > 0 else f"{-offset} days ago"


def agenda(day, offset=0):
    """Return (header, body) for `day` (`offset` days from today); body is Pango markup."""
    header = day.strftime("%A, %B %-d")
    if offset:
        header += f" · {relative_day(offset)}"
    if not URLS_FILE.exists():
        return header, f"No calendars configured.\nAdd iCal URLs to {URLS_FILE}"
    all_day, timed, errors = todays_events(day)
    lines = []
    for title, color in all_day:  # flag, then the title wrapped with a hanging indent
        wrapped = textwrap.wrap(title, WIDTH - 3) or [""]
        lines.append(f"<span color='{color}'>󰈻</span>  {html.escape(wrapped[0])}")
        lines += [f"   {html.escape(line)}" for line in wrapped[1:]]
    if all_day and timed:
        lines.append("")
    if timed:
        lines += timeline(timed, day, datetime.now() if offset == 0 else None)
    if not all_day and not timed:
        lines.append(f"<span color='{DIM}'>Nothing scheduled {relative_day(offset) if abs(offset) <= 1 else ''}</span>")
    if errors:
        lines += ["", f"<span color='{RED}'>{errors} calendar(s) failed to load</span>"]
    return header, "\n".join(lines)


def safe_agenda(day, offset=0):
    try:
        return agenda(day, offset)
    except Exception as e:  # never break the bar over a bad feed
        return "agenda error", f"<span color='{RED}'>{html.escape(str(e))}</span>"


def popup_open():
    return subprocess.run(["pgrep", "-f", str(POPUP)], capture_output=True).returncode == 0


def close_popup():
    subprocess.run(["pkill", "-f", str(POPUP)])
    for _ in range(20):  # wait (up to 1s) for it to exit so the tooltip check sees it gone
        if not popup_open():
            break
        time.sleep(0.05)
    subprocess.run(["pkill", "-RTMIN+9", "waybar"])  # bring the hover tooltip back


def popup():
    """Open the agenda popup window, or close it if it's already open.

    Signals waybar so the hover tooltip is hidden while the popup is open, and
    starts a watcher that closes the popup on the next workspace switch.
    """
    if popup_open():
        close_popup()
        return
    subprocess.Popen([str(POPUP)], start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["pkill", "-RTMIN+9", "waybar"])
    subprocess.run(["pkill", "-f", f"{__file__} watch"])  # at most one watcher at a time
    subprocess.Popen([sys.executable, __file__, "watch"], start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def render(today, offset):
    """Print {header, body} JSON for the popup window."""
    header, body = safe_agenda(today + timedelta(days=offset), offset)
    print(json.dumps({"header": header, "body": body, "width": WIDTH}))


def watch_workspace_switch():
    """Block until sway focuses another workspace, then close the popup."""
    sub = subprocess.Popen(["swaymsg", "-r", "-t", "subscribe", "-m", '["workspace"]'],
                           stdout=subprocess.PIPE, text=True)
    for line in sub.stdout:  # one JSON event per line
        if json.loads(line).get("change") == "focus":
            close_popup()
            break
    sub.terminate()


def main():
    today = date.today()
    if sys.argv[1:] == ["refresh"]:
        for f in CACHE_DIR.glob("*.ics"):
            f.unlink()
        return
    if sys.argv[1:] == ["popup"]:
        popup()
        return
    if sys.argv[1:] == ["watch"]:
        watch_workspace_switch()
        return
    if sys.argv[1:2] == ["render"] and len(sys.argv) == 3:
        render(today, int(sys.argv[2]))
        return
    if popup_open():
        tip = ""  # popup already shows the agenda; an empty tooltip means no tooltip
    else:
        header, body = safe_agenda(today)
        tip = f"<span color='{LAVENDER}'><b>{html.escape(header)}</b></span>\n\n{body}"
    print(json.dumps({"text": f"󰃭 {today.strftime('%a %Y-%m-%d')}", "tooltip": tip}))


if __name__ == "__main__":
    main()
