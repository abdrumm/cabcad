"""Install packet for the outside installer (Hyatt quote request), Brook Dec 9 2026: one sheet,
front elevation in install order with install dimensions, header block, minimal install notes,
no shop content (door sizes, NO DRILL, shelf lines), unknown header fields print TBD."""
import re

import pytest

from cabgen.client_sheet import load_job
from cabgen.hyatt_packet import header_rows, install_notes, render
from tests.test_carpenter_v2 import CSV


@pytest.fixture(scope="module")
def job(tmp_path_factory):
    p = tmp_path_factory.mktemp("hyatt") / "dunlap.csv"
    csv = CSV.replace("# upper_filler_side=right\n",
                      "# upper_filler_side=right\n# note=TOP|No countertop. Existing top is reused.\n")
    p.write_text(csv, encoding="utf-8")
    return load_job(p)


def _texts(svg) -> list[str]:
    return re.findall(r"<text[^>]*>([^<]*)</text>", "\n".join(svg.parts))


def test_header_unknown_values_print_tbd(job):
    rows = dict(header_rows(job))
    assert rows["Job #"] == "260591"
    assert rows["Client"] == "Dunlap & Company"
    assert rows["Project"] == "Atterbury UAS Facility"
    assert rows["Install address"] == "TBD"          # the CSV says "TBD - delivery only"
    assert rows["Site contact"] == "Brook Drumm (PM)"
    assert rows["Site phone"] == "TBD"
    assert rows["Install date / time"] == "TBD"


def test_install_notes_come_from_the_job(job):
    notes = dict(install_notes(job))
    assert notes["Sink base"] == "B2."
    assert 'Bottoms 54" above floor' in notes["Uppers"] and 'U4 at 72"' in notes["Uppers"]
    assert notes["Pulls"].startswith("(12)")
    assert "B1 right, B3 left, U1 right, U3 left" in notes["Pulls"]
    assert "No countertop" in notes["Counter"]


def test_sheet_has_install_dims_and_no_shop_content(job):
    svg = render(job, "v1")
    import html
    t = html.unescape(" ".join(_texts(svg)))
    for code in ("B1", "B2", "B3", "U1", "U2", "U3", "U4", "UF"):
        assert code in t
    assert '54" AFF' in t and '72" AFF' in t
    assert "NO DRILL" not in t
    assert "DOOR" not in t
    for word in ("CabCad", "Grok", "Fusion", "CE Pipeline"):
        assert word.lower() not in t.lower()
    sizes = [float(x) * 72 for x in re.findall(r'font-size="([\d.]+)"', "\n".join(svg.parts))]
    assert min(sizes) >= 7.99
