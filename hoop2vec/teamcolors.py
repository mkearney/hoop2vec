"""Colors for the college teams that ESPN lists as plain black or gray, or without any. They come from each school's own
logo or brand guide. Both sites share this file (scripts/share_ui.py)."""
from __future__ import annotations

# ESPN's team id, the same in basketball and football: main color, alternate
COLORS = {
    "88": ("002856", "cf102d"),      # Southern Indiana
    "91": ("7a303f", "808285"),      # Bellarmine
    "284": ("342a7b", "231f20"),     # Stonehill
    "292": ("dc6000", "092140"),     # UT Rio Grande Valley
    "2097": ("000000", "ff4713"),    # Campbell
    "2110": ("4e2683", "959ca1"),    # Central Arkansas
    "2130": ("006939", "000000"),    # Chicago State
    "2197": ("133595", "bebab9"),    # Eastern Illinois
    "2217": ("d0252e", "231f20"),    # Fairfield
    "2320": ("ed1944", "231f20"),    # Lamar
    "2330": ("00452a", "fce300"),    # Le Moyne
    "2341": ("69b3e7", "ffc72c"),    # Long Island University (football)
    "2349": ("00529c", "cf1f2f"),    # UMass Lowell
    "2385": ("036857", "022f65"),    # Mercyhurst
    "2453": ("592b82", "ffb92a"),    # North Alabama
    "2627": ("592b82", None),        # Tarleton State
    "2771": ("01356d", "f8b713"),    # Merrimack
    "2815": ("221f1f", "b3a068"),    # Lindenwood
    "2837": ("00386c", "ffc333"),    # East Texas A&M
    "2856": ("002453", "a27400"),    # California Baptist
    "2900": ("512873", None),        # St. Thomas
    "2916": ("d0333a", "231f20"),    # Incarnate Word
    "3101": ("ba1c21", "003058"),    # Utah Tech
    "110242": ("0072ce", "00af66"),  # West Florida (football)
}


def college_colors(team_id, color=None, alt=None) -> tuple[str | None, str | None]:
    """A college team's main color and alternate: ours if it's listed here, or else the ones given."""
    return COLORS.get(str(team_id), (color, alt))
