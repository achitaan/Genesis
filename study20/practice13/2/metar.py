"""METAR decoder: turns coded airport weather reports into plain English.

Each input line holds one report, such as

    METAR EGLL 241150Z 24012G25KT 9999 -RA BKN012 11/09 Q1008 NOSIG

Lines starting with '#' are comments and an indented line continues the
report above it.  Each report is decoded, checked for contradictions and
given a flight category; a summary of all stations follows at the end.
"""

import math
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field

METRES_PER_MILE = 1609.344
KNOTS_PER_MPS = 1.943844
HPA_PER_INCH = 33.8639

COMPASS = ["north", "north-east", "east", "south-east",
           "south", "south-west", "west", "north-west"]
CLOUD_COVER = {"FEW": "few clouds", "SCT": "scattered clouds",
               "BKN": "broken cloud", "OVC": "overcast"}
DESCRIPTORS = {"MI": "shallow", "BC": "patches of", "PR": "partial", "DR": "drifting",
               "BL": "blowing", "SH": "showers of", "TS": "thunderstorm with",
               "FZ": "freezing"}
PHENOMENA = {"DZ": "drizzle", "RA": "rain", "SN": "snow", "SG": "snow grains",
             "PL": "ice pellets", "GR": "hail", "GS": "small hail", "BR": "mist",
             "FG": "fog", "FU": "smoke", "VA": "volcanic ash", "DU": "dust",
             "SA": "sand", "HZ": "haze", "SQ": "squalls", "FC": "funnel cloud",
             "SS": "sandstorm", "DS": "duststorm"}
TRENDS = {"NOSIG": "no significant change expected",
          "BECMG": "becoming", "TEMPO": "temporarily"}
CATEGORIES = ["VFR", "MVFR", "IFR", "LIFR"]     # from the best to the worst


class ReportError(Exception):
    """The report as a whole cannot be decoded."""


@dataclass
class Report:
    station: str
    day: int
    time: str
    notes: list[tuple[str, str]] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    wind_knots: float | None = None
    gust_knots: float | None = None
    visibility: float | None = None     # metres
    ceiling: int | None = None          # feet, lowest broken or overcast layer
    sky_reported: bool = False
    layers: list[int] = field(default_factory=list)
    weather: list[str] = field(default_factory=list)
    temperature: int | None = None
    dew_point: int | None = None
    pressure: float | None = None       # hectopascals

    def note(self, heading: str, text: str) -> None:
        self.notes.append((heading, text))


# ------------------------------------------------------------ group decoders
#
# Each decoder receives the report and the match of its pattern, and either
# records what the group says or raises ValueError for an impossible value.

Decoder = Callable[[Report, re.Match[str]], None]
DECODERS: list[tuple[re.Pattern[str], Decoder]] = []


def group(pattern: str) -> Callable[[Decoder], Decoder]:
    """Register a decoder for the groups which match the pattern in full."""
    def register(decoder: Decoder) -> Decoder:
        DECODERS.append((re.compile(pattern), decoder))
        return decoder
    return register


def compass_point(degrees: int) -> str:
    return COMPASS[round(degrees / 45) % 8]


@group(r"AUTO|COR")
def decode_modifier(report: Report, match: re.Match[str]) -> None:
    meaning = {"AUTO": "made by an automatic station", "COR": "a corrected report"}
    report.note("report", meaning[match[0]])


@group(r"(\d{3}|VRB)(\d{2,3})(?:G(\d{2,3}))?(KT|MPS)")
def decode_wind(report: Report, match: re.Match[str]) -> None:
    direction, speed_text, gust_text, unit = match.groups()
    factor = KNOTS_PER_MPS if unit == "MPS" else 1.0
    speed = int(speed_text) * factor
    if direction != "VRB" and int(direction) > 360:
        raise ValueError("wind direction above 360 degrees")
    if gust_text and int(gust_text) <= int(speed_text):
        raise ValueError("gusts no stronger than the wind")

    report.wind_knots = speed
    if speed == 0:
        report.note("wind", "calm")
        return
    if direction == "VRB":
        text = "variable"
    else:
        text = f"from the {compass_point(int(direction))} ({int(direction)} degrees)"
    text += f" at {speed:.0f} knots"
    if gust_text:
        report.gust_knots = int(gust_text) * factor
        text += f", gusting to {report.gust_knots:.0f}"
    report.note("wind", text)


@group(r"(\d{3})V(\d{3})")
def decode_wind_range(report: Report, match: re.Match[str]) -> None:
    low, high = int(match[1]), int(match[2])
    if max(low, high) > 360:
        raise ValueError("wind direction above 360 degrees")
    report.note("wind", f"swinging between {low} and {high} degrees")


@group(r"CAVOK")
def decode_cavok(report: Report, _: re.Match[str]) -> None:
    report.visibility = 10000
    report.sky_reported = True
    report.note("visibility", "10 km or more, no low cloud, no weather")


@group(r"(\d{4})(N|NE|E|SE|S|SW|W|NW)?")
def decode_visibility_metres(report: Report, match: re.Match[str]) -> None:
    metres = int(match[1])
    if match[2]:
        report.note("visibility", f"{metres} m towards {match[2]}")
        return
    report.visibility = 10000 if metres == 9999 else metres
    if metres == 9999:
        text = "10 km or more"
    elif metres >= 5000:
        text = f"{metres / 1000:g} km"
    else:
        text = f"{metres} m"
    report.note("visibility", text)


@group(r"([MP])?(?:(\d+)_)?(\d+)(?:/(\d+))?SM")
def decode_visibility_miles(report: Report, match: re.Match[str]) -> None:
    prefix, whole, top, bottom = match.groups()
    if bottom and int(bottom) == 0:
        raise ValueError("fraction of a mile over zero")
    miles = int(whole or 0) + int(top) / int(bottom or 1)
    report.visibility = miles * METRES_PER_MILE
    limit = {"M": "less than ", "P": "more than ", None: ""}[prefix]
    label = "mile" if miles <= 1 else "miles"
    report.note("visibility", f"{limit}{miles:g} {label}")


@group(r"R(\d{2}[LCR]?)/([MP])?(\d{4})(FT)?(?:/?([UDN]))?")
def decode_runway_range(report: Report, match: re.Match[str]) -> None:
    runway, prefix, distance, feet, tendency = match.groups()
    if not 1 <= int(runway[:2]) <= 36:
        raise ValueError("no such runway")
    limit = {"M": "less than ", "P": "more than ", None: ""}[prefix]
    text = f"{limit}{int(distance)} {'ft' if feet else 'm'} on runway {runway}"
    if tendency:
        text += {"U": ", improving", "D": ", worsening", "N": ", steady"}[tendency]
    report.note("visibility", text)


@group(rf"(\+|-|VC)?({'|'.join(DESCRIPTORS)})?((?:{'|'.join(PHENOMENA)})*)")
def decode_weather(report: Report, match: re.Match[str]) -> None:
    intensity, descriptor, codes = match.groups()
    if not descriptor and not codes:
        raise ValueError("no weather named")
    named = [PHENOMENA[codes[i:i + 2]] for i in range(0, len(codes), 2)]
    text = " and ".join(named)
    if descriptor:
        described = DESCRIPTORS[descriptor]
        if not named:
            described = {"TS": "thunderstorm", "SH": "showers"}.get(descriptor)
            if described is None:
                raise ValueError("descriptor without weather")
        text = f"{described} {text}".strip()
    if intensity == "VC":
        text += " in the vicinity"
    elif intensity:
        text = ("heavy " if intensity == "+" else "light ") + text
    report.weather.append(match[0])
    report.note("weather", text)


@group(r"(FEW|SCT|BKN|OVC)(\d{3})(CB|TCU)?")
def decode_cloud(report: Report, match: re.Match[str]) -> None:
    cover, height, kind = match[1], int(match[2]) * 100, match[3]
    report.sky_reported = True
    report.layers.append(height)
    if cover in ("BKN", "OVC") and (report.ceiling is None or height < report.ceiling):
        report.ceiling = height
    text = f"{CLOUD_COVER[cover]} at {height} ft"
    if kind:
        text += {"CB": " (cumulonimbus)", "TCU": " (towering cumulus)"}[kind]
    report.note("sky", text)


@group(r"VV(\d{3})")
def decode_vertical_visibility(report: Report, match: re.Match[str]) -> None:
    report.sky_reported = True
    report.ceiling = int(match[1]) * 100
    report.note("sky", f"hidden, vertical visibility {report.ceiling} ft")


@group(r"SKC|CLR|NSC|NCD")
def decode_clear_sky(report: Report, match: re.Match[str]) -> None:
    report.sky_reported = True
    clear = match[0] in ("SKC", "CLR")
    report.note("sky", "clear" if clear else "no significant cloud")


@group(r"(M?\d{2})/(M?\d{2})?")
def decode_temperature(report: Report, match: re.Match[str]) -> None:
    report.temperature = int(match[1].replace("M", "-"))
    text = f"{report.temperature} C"
    if match[2]:
        report.dew_point = int(match[2].replace("M", "-"))
        humidity = relative_humidity(report.temperature, report.dew_point)
        text += f", dew point {report.dew_point} C, humidity {min(humidity, 100):.0f}%"
    report.note("temperature", text)


@group(r"([QA])(\d{4})")
def decode_pressure(report: Report, match: re.Match[str]) -> None:
    value = int(match[2])
    pressure = value if match[1] == "Q" else value / 100 * HPA_PER_INCH
    if not 850 <= pressure <= 1100:
        raise ValueError("pressure out of range")
    report.pressure = pressure
    report.note("pressure", f"{report.pressure:.0f} hPa")


# ---------------------------------------------------------------- derivation

def relative_humidity(temperature: float, dew_point: float) -> float:
    """Percentage humidity from the Magnus formula."""
    def vapour_pressure(celsius: float) -> float:
        return math.exp(17.625 * celsius / (243.04 + celsius))
    return 100 * vapour_pressure(dew_point) / vapour_pressure(temperature)


def wind_chill(report: Report) -> float | None:
    """Felt temperature, defined only for cold air and a noticeable wind."""
    if report.temperature is None or report.wind_knots is None:
        return None
    kmh = report.wind_knots * 1.852
    if report.temperature > 10 or kmh < 4.8:
        return None
    factor = kmh ** 0.16
    return (13.12 + 0.6215 * report.temperature - 11.37 * factor
            + 0.3965 * report.temperature * factor)


def flight_category(report: Report) -> str | None:
    """The worse of the categories given by visibility and by cloud ceiling."""
    if report.visibility is None or not report.sky_reported:
        return None
    miles = report.visibility / METRES_PER_MILE
    ceiling = math.inf if report.ceiling is None else report.ceiling
    by_visibility = 3 if miles < 1 else 2 if miles < 3 else 1 if miles <= 5 else 0
    by_ceiling = (3 if ceiling < 500 else 2 if ceiling < 1000
                  else 1 if ceiling <= 3000 else 0)
    return CATEGORIES[max(by_visibility, by_ceiling)]


def contradictions(report: Report) -> list[str]:
    found = []
    if (report.temperature is not None and report.dew_point is not None
            and report.dew_point > report.temperature):
        found.append("the dew point is above the temperature")
    if report.layers != sorted(report.layers):
        found.append("cloud layers are not in rising order")
    if "FG" in report.weather and (report.visibility or 0) >= 1000:
        found.append("fog is reported with a visibility of 1000 m or more")
    snowing = any("SN" in code for code in report.weather)
    if snowing and report.temperature is not None and report.temperature > 6:
        found.append(f"snow is reported at {report.temperature} C")
    if report.wind_knots is None:
        found.append("the wind is missing")
    return found


# ------------------------------------------------------------------- reports

def decode_group(report: Report, code: str) -> None:
    if re.fullmatch(r"/+", code):
        return      # an instrument with nothing to say
    for pattern, decoder in DECODERS:
        match = pattern.fullmatch(code)
        if match:
            try:
                decoder(report, match)
            except ValueError as error:
                report.unknown.append(f"{code} ({error})")
            return
    report.unknown.append(code)


def decode_report(text: str) -> Report:
    # Whole miles and a fraction are written apart: make '1 1/2SM' one group.
    text = re.sub(r"(?<!\S)(\d{1,2}) (\d+/\d+SM)\b", r"\1_\2", text.rstrip("="))
    body, _, remarks = text.partition(" RMK")
    codes = body.split()
    if codes and codes[0] in ("METAR", "SPECI"):
        codes.pop(0)
    if not codes or not re.fullmatch(r"[A-Z][A-Z0-9]{3}", codes[0]):
        raise ReportError("no station at the start")
    if "NIL" in codes:
        raise ReportError(f"{codes[0]} sent no observation")
    issued = re.fullmatch(r"(\d{2})(\d{2})(\d{2})Z", codes[1]) if len(codes) > 1 else None
    if not issued:
        raise ReportError(f"{codes[0]} gives no time")
    day, hour, minute = map(int, issued.groups())
    if not 1 <= day <= 31 or hour > 23 or minute > 59:
        raise ReportError(f"{codes[0]} gives an impossible time, {codes[1]}")

    report = Report(codes[0], day, f"{hour:02}:{minute:02}")
    for index, code in enumerate(codes[2:], 2):
        if code in TRENDS:
            # What follows is a forecast and must not mix with observations.
            report.note("outlook", " ".join([TRENDS[code], *codes[index + 1:]]))
            break
        decode_group(report, code)
    if remarks.strip():
        report.note("remarks", remarks.strip())
    return report


def print_report(report: Report) -> None:
    print(f"{report.station}, day {report.day} at {report.time} UTC")
    previous = None
    for heading, text in report.notes:
        label = heading if heading != previous else ""
        print(f"  {label:<12} {text}")
        previous = heading
    chill = wind_chill(report)
    if chill is not None:
        print(f"  {'feels like':<12} {round(chill)} C")
    print(f"  {'category':<12} {flight_category(report) or 'unknown'}")
    for problem in contradictions(report):
        print(f"  check: {problem}")
    if report.unknown:
        print(f"  not understood: {', '.join(report.unknown)}")
    print()


def print_summary(reports: list[Report], failures: int) -> None:
    print(f"{len(reports)} reports decoded, {failures} failed")
    for category in CATEGORIES:
        stations = [r.station for r in reports if flight_category(r) == category]
        if stations:
            print(f"  {category:<5} {' '.join(dict.fromkeys(stations))}")
    extremes: list[tuple[str, Callable[[Report], float | None], str]] = [
        ("warmest", lambda r: r.temperature, "C"),
        ("coldest", lambda r: None if r.temperature is None else -r.temperature, "C"),
        ("windiest", lambda r: r.gust_knots or r.wind_knots, "knots"),
        ("highest", lambda r: r.pressure, "hPa"),
    ]
    for label, measure, unit in extremes:
        measured = [(value, r.station) for r in reports if (value := measure(r)) is not None]
        if measured:
            value, station = max(measured, key=lambda pair: pair[0])
            if label == "coldest":
                value = -value
            print(f"  {label:<9} {station} {value:.0f} {unit}")


def join_continuations(text: str) -> list[tuple[int, str]]:
    """Return (line number, whole report) pairs."""
    entries: list[tuple[int, str]] = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        if line[0].isspace() and entries:
            start, begun = entries[-1]
            entries[-1] = (start, f"{begun} {line.strip()}")
        else:
            entries.append((number, line.strip()))
    return entries


def main() -> None:
    reports = []
    failures = 0
    for number, text in join_continuations(sys.stdin.read()):
        try:
            report = decode_report(text)
        except ReportError as error:
            failures += 1
            print(f"line {number}: {error}\n")
        else:
            reports.append(report)
            print_report(report)
    print_summary(reports, failures)


if __name__ == "__main__":
    main()
