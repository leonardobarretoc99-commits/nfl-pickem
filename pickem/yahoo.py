"""Parse visible Yahoo tables from saved HTML. Scripts are never executed."""
from dataclasses import dataclass, field
from datetime import datetime
import re
from urllib.parse import parse_qs, urljoin, urlsplit

from lxml import etree, html

from .domain import DataError, League, game_key, stamp, team

BASE = "https://football.fantasysports.yahoo.com"
HIDDEN = {"--", "—", "–"}
XCLASS = 'contains(concat(" ", normalize-space(@class), " "), " {} ")'


@dataclass
class Page:
    kind: str
    url: str
    week: int | None
    games: list[tuple] = field(default_factory=list)
    people: list[tuple] = field(default_factory=list)
    picks: list[tuple] = field(default_factory=list)
    period_points: list[tuple] = field(default_factory=list)


def value(node):
    return " ".join(node.text_content().split())


def classes(node):
    return set(node.get("class", "").split())


def number(raw, label):
    if not re.fullmatch(r"\d+", raw):
        raise DataError(f"Invalid {label}: {raw!r}")
    return int(raw)


def spread(raw):
    raw = raw.strip().replace("−", "-")
    if raw.lower() in ("off", "n/a", "--", "—", ""):
        return None
    if raw.upper() in ("PK", "PICK", "PICK'EM", "EVEN"):
        return 0.0
    if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", raw):
        raise DataError(f"Unrecognized spread {raw!r}")
    line = float(raw)
    if abs(line) > 70 or line * 2 != round(line * 2):
        raise DataError(f"Spread outside supported half-points: {raw!r}")
    return line


def rows(node):
    return node.xpath("./tr|./thead/tr|./tbody/tr|./tfoot/tr")


def cells(row):
    return row.xpath("./th|./td")


def person(cell, league):
    found = []
    for anchor in cell.xpath(".//a[@href]"):
        path = urlsplit(anchor.get("href")).path
        match = re.fullmatch(rf"/pickem/{league.id}/(\d+)/?", path)
        if match:
            found.append((int(match.group(1)), value(anchor)))
    if len(found) != 1 or not found[0][1]:
        raise DataError("Participant row lacks one stable Yahoo pick-set ID and name")
    return found[0]


def page_urls(doc, pattern):
    hrefs = doc.xpath(
        '//link[@rel="canonical"]/@href | //meta[@property="og:url"]/@content'
        f' | //li[{XCLASS.format("selected")}]/a/@href'
    )
    matched = []
    for href in hrefs:
        url = urlsplit(urljoin(BASE, href))
        if url.hostname == urlsplit(BASE).hostname and re.fullmatch(pattern, url.path):
            matched.append(url)
    return matched


def selected_week(urls, league):
    values = {v for url in urls for v in parse_qs(url.query).get("week", [])}
    if len(values) != 1:
        raise DataError("Page needs exactly one identifiable Yahoo week")
    return league.check_week(number(values.pop(), "week"))


def group_page(doc, table, league):
    path = rf"/pickem/{league.id}/grouppicks/?"
    week = selected_week(page_urls(doc, path), league)
    page = Page("group", f"{BASE}/pickem/{league.id}/grouppicks?week={week}", week)
    grid = [cells(row) for row in rows(table)]
    labels = {value(row[0]).lower(): idx for idx, row in enumerate(grid) if row}
    try:
        f, s, u = (labels[label] for label in ("favored", "spread", "underdog"))
    except KeyError as err:
        raise DataError("Group Picks lacks favored, spread or underdog header") from err
    if not f < s < u or len({len(grid[i]) for i in (f, s, u)}) != 1:
        raise DataError("Group Picks headers have incompatible columns")
    columns = []
    for i in range(1, len(grid[f])):
        fav_raw, dog_raw, line_raw = (value(grid[j][i]) for j in (f, u, s))
        if not (fav_raw or dog_raw or line_raw):
            if i != len(grid[f]) - 1:
                raise DataError("Blank column interrupts the Group Picks matchup headers")
            continue
        fav, dog = team(fav_raw), team(dog_raw)
        key = game_key(league.season, week, fav, dog)
        markers = [code for code, j in ((fav, f), (dog, u))
                   if "yspNflPickWin" in classes(grid[j][i])]
        if len(markers) > 1 or key in {col[1] for col in columns}:
            raise DataError(f"Conflicting winner or duplicate matchup {key}")
        line = spread(line_raw)
        if line is None and line_raw.lower() != "off":
            raise DataError(f"Yahoo has not supplied an official spread or Off marker for {key}")
        if line is not None and line < 0:
            raise DataError("Group Picks spread must be an unsigned magnitude")
        columns.append((i, key, fav, dog, line, set(markers)))

    if not columns:
        raise DataError("No matchups in Group Picks")
    seen = set()
    revealed = set()
    hidden = set()
    headings = [i for i in range(u + 1, len(grid))
                if grid[i] and any("sum-header" == cell.get("id") for cell in grid[i])]
    if len(headings) != 1:
        raise DataError("Group Picks lacks one participant/points heading")
    for row in grid[headings[0] + 1:]:
        if len(row) != len(columns) + 2 or "sum" not in classes(row[-1]):
            raise DataError("Unexpected Group Picks participant row layout")
        pid, name = person(row[0], league)
        if pid in seen:
            raise DataError(f"Duplicate pick-set ID {pid}")
        seen.add(pid)
        total = number(value(row[-1]), "weekly points")
        correct = 0
        for i, key, fav, dog, _, winners in columns:
            cell = row[i]
            raw = value(cell)
            flags = classes(cell) & {"correct", "incorrect"}
            if len(flags) > 1:
                raise DataError("A pick has both grading classes")
            marked = next(iter(flags), None)
            selected = team(raw) if raw and raw not in HIDDEN else None
            if selected is not None and selected not in (fav, dog):
                raise DataError(f"Pick {raw!r} is outside matchup {key}")
            if marked and selected is None:
                raise DataError("A graded pick lacks a team")
            if marked:
                winners.add(selected if marked == "correct" else dog if selected == fav else fav)
                correct += marked == "correct"
            if selected and pid != league.my_pick_set:
                revealed.add(key)
            elif raw in HIDDEN:
                hidden.add(key)
            visible = "visible" if selected else "mask" if raw in HIDDEN else "blank"
            page.picks.append((pid, key, selected, visible, marked, raw))
        if correct != total:
            raise DataError(f"Pick-set {pid} scores {correct} from grades, Yahoo shows {total}")
        page.people.append((pid, name, len(seen), total))

    validate_people(seen, league)
    for order, key, fav, dog, line, winners in columns:
        if len(winners) > 1:
            raise DataError(f"Pick grades disagree about the winning side in {key}")
        winner = next(iter(winners), None)
        visibility = "revealed" if winner or key in revealed else "masked" if key in hidden else "unknown"
        if visibility == "revealed" and key in hidden:
            raise DataError(f"Both revealed opponents and masked cells for {key}")
        page.games.append((key, order, fav, dog, line, winner, visibility))
    winners_by_game = {g[0]: g[5] for g in page.games}
    for _, key, selected, _, marked, _ in page.picks:
        winning = winners_by_game[key]
        if selected and winning and marked != ("correct" if selected == winning else "incorrect"):
            raise DataError(f"Unreconciled grade in resolved game {key}")
    return page


def validate_people(ids, league):
    if len(ids) != league.participants or league.my_pick_set not in ids:
        raise DataError(f"Expected {league.participants} pick sets including {league.my_pick_set}, found {len(ids)}")


def performance_page(table, league):
    page = Page("performance", f"{BASE}/pickem/{league.id}/weeklyperformance", None)
    grid = [cells(row) for row in rows(table)]
    headings = [value(cell) for cell in grid[0]]
    periods = list(range(1, league.periods + 1))
    expected = [f"Wk {i}" if i <= league.regular_weeks else f"P{i-league.regular_weeks}" for i in periods]
    if headings != ["Rank", "Pick Set Name", *expected, "Total Pts"]:
        raise DataError("Weekly Performance headings do not match configured schedule")
    ids = set()
    for row in grid[1:]:
        if len(row) != len(headings):
            raise DataError("Weekly Performance row has unexpected width")
        rank = number(value(row[0]), "Yahoo rank")
        pid, name = person(row[1], league)
        if pid in ids:
            raise DataError(f"Duplicate pick-set ID {pid}")
        ids.add(pid)
        total = number(value(row[-1]), "cumulative points")
        scores = [number(value(cell), "period points") for cell in row[2:-1]]
        if sum(scores) != total:
            raise DataError(f"Pick-set {pid} has cumulative points inconsistent with periods")
        page.people.append((pid, name, rank, total))
        for week, score, cell in zip(periods, scores, row[2:-1], strict=True):
            page.period_points.append((pid, week, score, "weekly-winner" in classes(cell)))
    validate_people(ids, league)
    return page


def kickoff(text, season, week, regular_weeks):
    date_pattern = r"(\w+), ([A-Za-z]{3}) (\d{1,2}), (\d{1,2}:\d{2}) ([ap]m) ([A-Z]{2,4})"
    match = re.fullmatch(date_pattern, text)
    if not match:
        raise DataError(f"Unrecognized Yahoo kickoff {text!r}")
    weekday, month, day, clock, meridian, tz = match.groups()
    months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
    zones = {"EST": "-0500", "EDT": "-0400", "ET": None, "PST": "-0800", "PDT": "-0700",
             "CST": "-0600", "CDT": "-0500", "MST": "-0700", "MDT": "-0600", "UTC": "+0000"}
    if month not in months or tz not in zones:
        raise DataError(f"Unsupported month or time zone in Yahoo kickoff {text!r}")
    month_number = months.index(month) + 1
    # January and February postseason and end-of-regular-season games belong to the next calendar year.
    year = season + int(month_number <= 2 and week >= regular_weeks - 2)
    if zones[tz] is None:
        from zoneinfo import ZoneInfo
        dt = datetime.strptime(f"{year}-{month_number}-{day} {clock} {meridian.upper()}", "%Y-%m-%d %I:%M %p")
        dt = dt.replace(tzinfo=ZoneInfo("America/New_York"))
    else:
        dt = datetime.strptime(f"{year}-{month_number}-{day} {clock} {meridian.upper()} {zones[tz]}",
                               "%Y-%m-%d %I:%M %p %z")
    weekdays = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
    if weekdays[dt.weekday()] != weekday:
        raise DataError(f"Kickoff weekday conflicts with configured season: {text!r}")
    return stamp(dt)


def percentage(raw):
    if raw in {"N/A", "--", "—", ""}:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?%", raw) and float(raw[:-1]) <= 100:
        return float(raw[:-1]) / 100
    raise DataError(f"Invalid Yahoo pick percentage {raw!r}")


def one(nodes, description):
    if len(nodes) != 1:
        raise DataError(f"Expected one {description}, found {len(nodes)}")
    return nodes[0]


def distribution_page(doc, boxes, league):
    urls = page_urls(doc, r"/pickem/pickdistribution/?")
    week = selected_week(urls, league)
    populations = {v for url in urls for v in parse_qs(url.query, keep_blank_values=True).get("type", [])}
    if populations != {"s"}:
        raise DataError("National distribution must be Yahoo Spread Only (type=s)")
    page = Page("distribution", f"{BASE}/pickem/pickdistribution?type=s&week={week}", week)
    keys = set()
    for box in boxes:
        headings = box.xpath(".//table/thead/tr/th")
        if len(headings) != 3:
            raise DataError("National distribution is missing matchup team abbreviations")
        fav, dog = team(value(headings[0])), team(value(headings[2]))
        key = game_key(league.season, week, fav, dog)
        if key in keys:
            raise DataError(f"Duplicate distribution matchup {key}")
        keys.add(key)
        teams = []
        for kind in ("favorite", "underdog"):
            dl = one(box.xpath(f'.//dl[{XCLASS.format(kind)}]'), f"{kind} distribution")
            display = value(one(dl.xpath(f'./dd[{XCLASS.format("team")}]'), "distribution team"))
            share = percentage(value(one(dl.xpath(f'./dd[{XCLASS.format("percent")}]'), "pick percentage")))
            line_match = re.search(r"\(([-+−]?\d+(?:\.\d+)?|PK|OFF)(?:\s*pts?)?\)\s*$", display, re.I)
            teams.append((display.startswith("@"), spread(line_match[1]) if line_match else None, share))
        (fav_home, fline, fshare), (dog_home, dline, dshare) = teams
        if (fline is None) != (dline is None) or (fline is not None and (fline > 0 or fline + dline != 0)):
            raise DataError(f"Distribution spreads disagree for {key}")
        if fav_home and dog_home:
            raise DataError(f"Both distribution teams marked home for {key}")
        if fshare is not None and dshare is not None and abs(fshare + dshare - 1) > 0.011:
            raise DataError(f"Distribution shares do not sum to 100% for {key}")
        home = fav if fav_home else dog if dog_home else None
        header = value(one(box.xpath(f'.//div[{XCLASS.format("hd")}]/h4'), "distribution kickoff"))
        page.games.append((key, fav, dog, home, fline, fshare, dshare,
                           kickoff(header, league.season, week, league.regular_weeks), header))
    return page


def parse(raw, league):
    try:
        doc = html.fromstring(raw, parser=html.HTMLParser(encoding="utf-8", no_network=True))
    except (etree.ParserError, ValueError) as err:
        raise DataError("File is not a readable Yahoo HTML page") from err
    tables = doc.xpath(f'//div[@id="ysf-group-picks"]//table[{XCLASS.format("yspNflPickGroupPickTable")}]')
    if tables:
        return group_page(doc, one(tables, "Group Picks table"), league)
    boxes = doc.xpath(f'//div[{XCLASS.format("ysf-matchup-dist")}]')
    if boxes:
        return distribution_page(doc, boxes, league)
    tables = doc.xpath('//table[.//th[normalize-space(.)="Pick Set Name"] and .//th[normalize-space(.)="Total Pts"]]')
    if tables:
        if not page_urls(doc, rf"/pickem/{league.id}/weeklyperformance/?"):
            raise DataError("Weekly Performance URL does not match this league")
        return performance_page(one(tables, "Weekly Performance table"), league)
    if page_urls(doc, rf"/pickem/{league.id}/\d+/picks/?"):
        return None
    raise DataError("No supported Yahoo table found. Check sign-in, page type and HTML export format.")
