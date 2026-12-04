import functools
import logging
import os
import unicodedata
import zoneinfo
from collections.abc import Iterable
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ZoneTables:
    """Country names and the time zones assigned to each country code."""

    countries: dict[str, str]
    zones: dict[str, frozenset[str]]


_ALIASES: dict[str, str] = {
    "United States of America": "US",
    "USA": "US",
    "US": "US",
    "Estados Unidos": "US",
    "Estados Unidos de América": "US",
    "EE. UU.": "US",
    "EEUU": "US",
    "EUA": "US",
    "United Kingdom": "GB",
    "UK": "GB",
    "Great Britain": "GB",
    "England": "GB",
    "Scotland": "GB",
    "Wales": "GB",
    "Northern Ireland": "GB",
    "Reino Unido": "GB",
    "Gran Bretaña": "GB",
    "Inglaterra": "GB",
    "Escocia": "GB",
    "Gales": "GB",
    "Irlanda del Norte": "GB",
    "España": "ES",
    "Brasil": "BR",
    "República Dominicana": "DO",
    "Alemania": "DE",
    "Francia": "FR",
    "Italia": "IT",
    "Países Bajos": "NL",
    "Holanda": "NL",
    "Suiza": "CH",
    "Bélgica": "BE",
    "Irlanda": "IE",
    "Suecia": "SE",
    "Noruega": "NO",
    "Grecia": "GR",
    "Turquía": "TR",
    "Türkiye": "TR",
    "Rusia": "RU",
    "Japón": "JP",
    "South Korea": "KR",
    "Corea del Sur": "KR",
    "Nueva Zelanda": "NZ",
    "Filipinas": "PH",
    "Marruecos": "MA",
    "Sudáfrica": "ZA",
    "Egipto": "EG",
    "Belice": "BZ",
    "Trinidad y Tobago": "TT",
}


def normalise_place(text: str) -> str:
    """Fold accents, punctuation and whitespace for matching place names."""
    folded = unicodedata.normalize("NFKD", text)
    unaccented = "".join(char for char in folded if not unicodedata.combining(char))
    return " ".join(unaccented.casefold().replace("&", " and ").replace(".", "").split())


def country_code(city: str, tables: ZoneTables) -> str | None:
    """Return the recognised country code at the end of a city line."""
    parts = [part.strip() for part in city.split(",") if part.strip()]
    return tables.countries.get(normalise_place(parts[-1])) if parts else None


def fits_country(city: str, timezone: str, tables: ZoneTables) -> bool:
    """Check a zone against the country named at the end of a city line; no recognised country, no fit."""
    code = country_code(city, tables)
    return code is not None and timezone in tables.zones.get(code, frozenset())


def _zone_links(directory: str) -> list[tuple[str, str]]:
    """The (target, old name) pairs `tzdata.zi` declares; none when the file is absent or unreadable."""
    try:
        with open(os.path.join(directory, "tzdata.zi"), encoding="utf-8") as file:
            lines = file.readlines()
    except (OSError, UnicodeDecodeError):
        return []
    return [(fields[1], fields[2]) for fields in (line.split() for line in lines) if len(fields) == 3 and fields[0] == "L"]


def load_zone_tables(directories: Iterable[str]) -> ZoneTables | None:
    """Read country names and zone assignments from the system zone database."""
    for directory in directories:
        iso_path = os.path.join(directory, "iso3166.tab")
        if not os.path.exists(iso_path):
            continue
        try:
            with open(iso_path, encoding="utf-8") as file:
                iso_lines = file.readlines()
            with open(os.path.join(directory, "zone.tab"), encoding="utf-8") as file:
                zone_lines = file.readlines()
            with open(os.path.join(directory, "zone1970.tab"), encoding="utf-8") as file:
                zone1970_lines = file.readlines()
        except (OSError, UnicodeDecodeError):
            return None

        countries: dict[str, str] = {}
        for line in iso_lines:
            if line.strip() and not line.startswith("#"):
                code, separator, name = line.rstrip("\r\n").partition("\t")
                if separator:
                    countries[normalise_place(name)] = code

        zones: dict[str, set[str]] = {}
        for lines in (zone_lines, zone1970_lines):
            for line in lines:
                if not line.strip() or line.startswith("#"):
                    continue
                fields = line.rstrip("\r\n").split("\t")
                if len(fields) < 3:
                    continue
                for code in fields[0].split(","):
                    zones.setdefault(code, set()).add(fields[2])

        # an old name of a zone (Europe/Kiev) is accepted by ZoneInfo, so it belongs where its target does
        for target, old_name in _zone_links(directory):
            for names in zones.values():
                if target in names:
                    names.add(old_name)

        countries.update({normalise_place(name): code for name, code in _ALIASES.items()})
        return ZoneTables(countries, {code: frozenset(names) for code, names in zones.items()})
    return None


class ZoneTablesMissing(RuntimeError):
    """The system zone tables could not be read."""


def require_zone_tables() -> ZoneTables:
    """Return the system zone tables, or raise: without them every location reads ambiguous and sign-up never ends."""
    tables = zone_tables()
    if tables is None:
        raise ZoneTablesMissing(f"the time zone tables (iso3166.tab, zone.tab, zone1970.tab) are not readable in {list(zoneinfo.TZPATH)}; install the system's tzdata")
    return tables


@functools.cache
def zone_tables() -> ZoneTables | None:
    """Load the system country and zone tables once for this process."""
    tables = load_zone_tables(zoneinfo.TZPATH)
    if tables is None:
        logger.error("location: the time zone tables could not be read")
    return tables
