"""WCAG 2.2 contrast check for the UI's design tokens.

    python tests/test_contrast.py [path/to/tokens.css]

Parses the colour tokens out of the stylesheet the app actually loads, so the
check cannot drift from what ships. Both themes are checked independently.

Thresholds:
  1.4.3  Contrast (Minimum)   AA:  4.5:1 normal text, 3:1 large text
  1.4.6  Contrast (Enhanced)  AAA: 7:1 normal text, 4.5:1 large text
  1.4.11 Non-text Contrast    3:1 for graphical objects needed to understand the
                              content, and for focus indicators

Text pairs are asserted at the AAA 7:1 level, not the AA 4.5:1 minimum. AA is
what the spec requires; it is also, at the small mono sizes a dashboard uses,
the point where text is legible without being comfortable. Passing AAA costs
nothing here beyond picking darker amber and greys.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT = ROOT / "web" / "src" / "shared" / "tokens.css"


def relative_luminance(hex_colour: str) -> float:
    h = hex_colour.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    h = h[:6]  # trailing alpha is an overlay; the base colour is what we judge
    channels = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255
        channels.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = channels
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    la, lb = relative_luminance(a), relative_luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def extract_themes(css: str) -> dict[str, dict[str, str]]:
    blocks = {
        "light": re.search(r":root\s*\{(.*?)\}", css, re.S),
        "dark": re.search(r":root\[data-theme='dark'\]\s*\{(.*?)\}", css, re.S),
    }
    themes: dict[str, dict[str, str]] = {}
    for name, match in blocks.items():
        if not match:
            raise SystemExit(f"could not find the {name} token block")
        themes[name] = dict(
            re.findall(r"--([a-z-]+)\s*:\s*(#[0-9a-fA-F]{3,8})", match.group(1))
        )
    return themes


# (foreground, background, required ratio, what it is)
# 7.0 = SC 1.4.6 (AAA) for text. 3.0 = SC 1.4.11 for meaningful graphics.
CHECKS = [
    ("ink", "panel", 7.0, "body text on a panel"),
    ("ink", "ground", 7.0, "body text on the page"),
    ("muted", "ground", 7.0, "lede and captions on the page"),
    ("muted", "panel", 7.0, "captions, table headers, axis labels"),
    ("signal", "panel", 7.0, "stage headings, URLs, step labels, buttons"),
    ("signal", "ground", 7.0, "stage numbers on the page"),
    ("alert", "panel", 7.0, "anomaly chips, flagged counts, hot KPI"),
    ("alert", "ground", 7.0, "alert text on the page"),
    ("up", "panel", 7.0, "positive drift and healthy status"),
    ("down", "panel", 7.0, "negative drift"),
    # The trace and markers carry meaning, so 1.4.11 applies to them.
    ("signal", "panel", 3.0, "chart trace (graphical object)"),
    ("alert", "panel", 3.0, "anomaly markers and dots (graphical object)"),
    ("signal", "ground", 3.0, "focus indicator against the page"),
    ("signal", "panel", 3.0, "focus indicator against a panel"),
]

# Tinted surfaces, which the token list above cannot see.
#
# Several components sit coloured text on a background tinted with that same
# colour: the flagged KPI, the flagged badge on a chart card, the active feed
# toggle, the step-number disc, the primary capture button. Every one of those
# raises the background toward the foreground and so eats contrast, and none of
# them is a token, so a check that only reads :root passes while the rendered
# page does not. Two of these shipped at 6.2 and 6.5 before this ran.
#
# (text token, tint token, percent, mode, base token, required, what)
#
# mode distinguishes the two things the components write, which do NOT resolve to
# the same colour:
#   "mix"  color-mix(in oklab, tint N%, var(--base))  - two opaque colours,
#          interpolated in oklab, which is a perceptual space.
#   "over" color-mix(in oklab, tint N%, transparent)  - resolves to the tint at
#          N% alpha, and the compositing onto whatever is behind it then happens
#          in sRGB. Treating this one as an oklab mix reports up to 0.1 too high,
#          which is the wrong direction to be wrong in.
#
# The percent must match the color-mix() in the component. If you change one and
# not the other, this check is measuring a surface that no longer exists.
TINTED = [
    ("alert", "alert", 5, "mix", "panel", 7.0, "flagged count on its tinted KPI cell"),
    ("muted", "alert", 5, "mix", "panel", 7.0, "denominator under the flagged count"),
    ("signal", "signal", 5, "mix", "panel", 7.0, "active feed toggle"),
    ("signal", "signal", 4, "mix", "panel", 7.0, "capture button, at rest"),
    ("signal", "signal", 7, "mix", "panel", 7.0, "capture button, hovered"),
    ("alert", "alert", 7, "over", "panel", 7.0, "flagged badge on a chart card"),
    ("signal", "signal", 6, "over", "panel", 7.0, "step-number disc in How it works"),
    ("muted", "ink", 4, "over", "panel", 7.0, "muted columns under the row hover tint"),
    ("ink", "ink", 4, "over", "panel", 7.0, "symbol and score under the row hover tint"),
]

# Semi-transparent marks judged against the surface they sit on, rather than
# text judged against a surface. The severity stripes never carry anything the
# score beside them does not also state, so 1.4.11 is a courtesy here rather
# than a duty, but a stripe nobody can see is not worth drawing.
# (tint token, percent, base token, required, what)
MARKS = [
    ("alert", 62, "panel", 3.0, "mid-severity row stripe"),
    ("alert", 100, "panel", 3.0, "high-severity row stripe"),
]


def _srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(c: float) -> float:
    return c * 12.92 if c <= 0.0031308 else 1.055 * (c ** (1 / 2.4)) - 0.055


def _to_oklab(rgb: tuple[float, float, float]) -> tuple[float, float, float]:
    r, g, b = (_srgb_to_linear(v) for v in rgb)
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (
        0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
        1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
        0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s,
    )


def _from_oklab(lab: tuple[float, float, float]) -> tuple[float, float, float]:
    L, a, b = lab
    l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    lin = (
        4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
        -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
        -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s,
    )
    return tuple(min(1.0, max(0.0, _linear_to_srgb(v))) for v in lin)


def _rgb(hex_colour: str) -> tuple[float, float, float]:
    h = hex_colour.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    h = h[:6]
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _hex(rgb: tuple[float, float, float]) -> str:
    return "#" + "".join(f"{round(v * 255):02x}" for v in rgb)


def mix_oklab(tint: str, percent: int, base: str) -> str:
    """What `color-mix(in oklab, tint percent%, base)` resolves to."""
    p = percent / 100
    a, b = _to_oklab(_rgb(tint)), _to_oklab(_rgb(base))
    return _hex(_from_oklab(tuple(p * a[i] + (1 - p) * b[i] for i in range(3))))


def over_srgb(tint: str, percent: int, base: str) -> str:
    """The tint at `percent` alpha, composited onto base the way a browser does."""
    p = percent / 100
    a, b = _rgb(tint), _rgb(base)
    return _hex(tuple(p * a[i] + (1 - p) * b[i] for i in range(3)))


SURFACE = {"mix": mix_oklab, "over": over_srgb}


def main(argv: list[str]) -> int:
    path = Path(argv[1]) if len(argv) > 1 else DEFAULT
    if not path.exists():
        print(f"{path} not found.", file=sys.stderr)
        return 1

    themes = extract_themes(path.read_text())
    failures = 0
    for theme, tokens in themes.items():
        print(f"\n=== {theme} ===")
        for fg, bg, need, what in CHECKS:
            if fg not in tokens or bg not in tokens:
                print(f"  SKIP  --{fg} or --{bg} missing from the {theme} block")
                continue
            ratio = contrast(tokens[fg], tokens[bg])
            ok = ratio >= need
            failures += not ok
            print(f"  {'ok  ' if ok else 'FAIL'} {ratio:5.2f}:1 (need {need}) "
                  f"{tokens[fg]} on {tokens[bg]} - {what}")

        for fg, tint, pct, mode, base, need, what in TINTED:
            if not {fg, tint, base} <= tokens.keys():
                print(f"  SKIP  a token for '{what}' is missing from {theme}")
                continue
            surface = SURFACE[mode](tokens[tint], pct, tokens[base])
            ratio = contrast(tokens[fg], surface)
            ok = ratio >= need
            failures += not ok
            print(f"  {'ok  ' if ok else 'FAIL'} {ratio:5.2f}:1 (need {need}) "
                  f"{tokens[fg]} on {surface} ({pct}% --{tint}) - {what}")

        for tint, pct, base, need, what in MARKS:
            if not {tint, base} <= tokens.keys():
                print(f"  SKIP  a token for '{what}' is missing from {theme}")
                continue
            mark = over_srgb(tokens[tint], pct, tokens[base])
            ratio = contrast(mark, tokens[base])
            ok = ratio >= need
            failures += not ok
            print(f"  {'ok  ' if ok else 'FAIL'} {ratio:5.2f}:1 (need {need}) "
                  f"{mark} against {tokens[base]} - {what}")

    print(f"\n{'FAILED' if failures else 'all pass'} ({failures} below threshold)")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
