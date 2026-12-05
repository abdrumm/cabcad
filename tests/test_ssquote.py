"""Stand-alone solid-surface quote (Dec 5, 2026, job 260709): sizes, finished ends, the sheet."""

import json
import shutil

import pytest

from cabgen import cli
from cabgen.ssquote import (
    FINISH_NOTE, SSError, SSQuote, Top, form_to_quote, job_260709, quote_to_form, ss_view,
)
from cabgen.web_ss import handle_ss, ss_form

NEEDS_RSVG = pytest.mark.skipif(shutil.which("rsvg-convert") is None, reason="rsvg-convert missing")


def _form_page(view=None, error=""):
    from cabgen.web import RUN_CSS, _own, _pills
    return ss_form(view or ss_view(None), error, run_css=RUN_CSS, pills=_pills, own=_own)


def test_job_260709_has_the_two_tops_brook_asked_for():
    q = job_260709()
    assert (q.job_no, q.client, q.job, q.rev) == (
        "260709", "Design & Build Corporation", "Major Tool Plant P20 Remodel", "A")
    a, b = q.tops
    assert (a.label, a.length, a.depth, a.thick, a.ends, a.splash, a.splash_h, a.sink, a.sink_by) == (
        "Top A", 102, 25, 1.5, "LR", "B", 4, "undermount", "sink by plumber")
    assert (b.label, b.length, b.depth, b.thick, b.ends, b.splash, b.sink) == (
        "Top B", 98, 25, 1.5, "R", "B", "none")
    assert a.finish_unchosen and b.finish_unchosen and q.finishes_unchosen
    assert q.top_count == 2


def test_quote_text_lists_sizes_ends_splash_and_the_sink():
    text = job_260709().quote_text()
    assert "Solid Surface Inc." in text
    assert '102" x 25" x 1 1/2"' in text and '98" x 25" x 1 1/2"' in text
    assert '102" x 4" (back)' in text and '98" x 4" (back)' in text
    assert "Finished ends: Left and Right" in text
    assert "Finished ends: Right" in text
    assert "Undermount. Sink size TBA. Sink provided by plumber. We will deliver to you. Cut sink hole after sink is received; sink centerline 19\" from left edge." in text
    assert "Sink cutout: none" in text
    assert FINISH_NOTE in text
    assert "unchosen, quote midgrade" in text


def test_quote_has_no_cabinet_or_overhang_notes():
    q = job_260709()
    assert q.forbidden() == []
    blob = (q.quote_text() + " " + a_page_svg()).lower()
    for word in ("cabinet", "overhang", "flush", "toe kick"):
        assert word not in blob


def a_page_svg() -> str:
    from cabgen.ss_sheet import quote_page
    return quote_page(job_260709(), date="December 5, 2026").to_string()


def test_sheet_has_plans_section_callout_and_the_title_block():
    svg = a_page_svg()
    assert "PLAN VIEW" in svg and "SECTION" in svg
    assert "Top A" in svg and "Top B" in svg
    assert "FIN. END" in svg
    assert "UNDERMOUNT SINK" in svg and "sink centerline 19&quot; from left edge" in svg
    assert "SOLID SURFACE INC." in svg
    assert FINISH_NOTE in svg
    assert "260709" in svg and "Design &amp; Build Corporation" in svg
    assert "Solid Surface Quote" in svg
    assert "1 1/2" in svg or "1-1/2" in svg
    assert ">4&quot;<" in svg or "4&quot;" in svg
    for word in ("cabinet", "overhang", "flush"):
        assert word not in svg.lower()


def test_form_round_trips_the_two_tops():
    q = job_260709()
    back = form_to_quote(quote_to_form(q))
    assert [(t.label, t.length, t.ends, t.sink, t.sink_by) for t in back.tops] == [
        (t.label, t.length, t.ends, t.sink, t.sink_by) for t in q.tops]
    view = ss_view(quote_to_form(q))
    assert view["tops"][0]["length"] == "102" and "L" in view["tops"][0]["ends"]
    assert view["tops"][1]["ends"] == {"R"} and view["tops"][1]["sink"] == "none"


def test_form_page_shows_the_tops_and_the_buttons():
    page = _form_page(ss_view(quote_to_form(job_260709())))
    assert 'data-tool="ss"' in page and 'data-path="/ss"' in page
    assert 'formaction="/ss-2d"' in page and 'formaction="/ss-text"' in page
    assert 'name="t1_length"' in page and 'name="t2_length"' in page
    assert 'value="102"' in page and 'value="98"' in page
    assert "undermount" in page and "sink by plumber" in page
    assert "+ Add a top" in page


def test_blank_form_has_one_starter_top():
    view = ss_view(None)
    assert len(view["tops"]) == 1 and view["tops"][0]["label"] == "Top A"
    assert view["tops"][0]["depth"] == "25" and view["tops"][0]["thick"] == "1.5"
    assert "B" in view["tops"][0]["splash"]


def test_bad_inputs_are_refused():
    with pytest.raises(SSError, match="at least one"):
        SSQuote(tops=[]).checked()
    with pytest.raises(SSError, match="length"):
        Top(label="X", length=3, depth=25).checked()
    with pytest.raises(SSError, match="sink"):
        Top(label="X", length=60, depth=25, sink="farmhouse").checked()


def test_chosen_finish_drops_the_midgrade_note():
    q = job_260709()
    q.tops[0].finish = "Corian Antarctic"
    q.tops[1].finish = "Corian Antarctic"
    q = q.checked()
    assert q.finish_note() == ""
    assert "Corian Antarctic" in q.quote_text()
    assert FINISH_NOTE not in q.quote_text()


@NEEDS_RSVG
def test_quote_pdf_and_text_through_the_form_handlers(tmp_path):
    from cabgen.web import RUN_CSS, _own, _pills
    form = quote_to_form(job_260709())
    form["item_name"] = "Solid surface tops"
    pdf, ctype, err = handle_ss(form, tmp_path, "2d", run_css=RUN_CSS, pills=_pills, own=_own)
    assert err == "" and ctype == "application/pdf" and pdf[:5] == b"%PDF-"
    text, ctype, err = handle_ss(form, tmp_path, "text", run_css=RUN_CSS, pills=_pills, own=_own)
    assert ctype.startswith("text/plain") and "Top A" in text.decode() and "Top B" in text.decode()
    out = tmp_path / "ss"
    assert (out / "260709-solid-surface-tops-2d.pdf").is_file()
    assert (out / "260709-solid-surface-tops.txt").is_file()


@NEEDS_RSVG
def test_cli_ssquote_writes_pdf_and_text(tmp_path, capsys):
    code = cli.main([
        "ssquote", "--job-260709", "--out", str(tmp_path), "--stem", "260709-ss-quote",
    ])
    assert code == 0
    assert (tmp_path / "260709-ss-quote-2d.pdf").is_file()
    text = (tmp_path / "260709-ss-quote.txt").read_text()
    assert "102" in text and "98" in text and FINISH_NOTE in text
    out = capsys.readouterr().out
    assert "260709-ss-quote-2d.pdf" in out


def test_sink_centerline_given_or_centred_over_a_cabinet():
    from cabgen.ssquote import DEFAULT_SINK_POS, SSError, Top
    assert DEFAULT_SINK_POS == "Sink size TBA. Sink provided by plumber. We will deliver to you."
    a = Top(label="A", length=102, sink="undermount", sink_x=19).checked()
    assert a.sink_x == 19 and a.sink_note() == "Sink size TBA. Sink provided by plumber. We will deliver to you. Cut sink hole after sink is received; sink centerline 19\" from left edge." and "TBD" not in a.sink_text()
    # helper: cabinet starts 1" in (the overhang), 36" wide -> centreline 19"
    b = Top(label="A", length=102, sink="undermount", cab_off=1, cab_w=36).checked()
    assert b.sink_x == 19.0
    # no location given: the note only, no "location TBD" text
    c = Top(label="A", length=102, sink="undermount").checked()
    assert c.sink_x == 0 and c.sink_text() == "Undermount. " + DEFAULT_SINK_POS + " Cut sink hole after sink is received."
    # an item saved with the old default picks up the new note
    d = Top(label="A", length=102, sink="undermount", sink_pos="location TBD, cutout per sink template").checked()
    assert d.sink_pos == DEFAULT_SINK_POS
    import pytest
    with pytest.raises(SSError, match="must be on the top"):
        Top(label="A", length=102, sink="undermount", sink_x=140).checked()


def test_sheet_marks_only_the_sink_centerline_no_cutout():
    from cabgen.ss_sheet import quote_page
    svg = "".join(quote_page(job_260709()).parts)
    assert "19&quot; to sink centerline" in svg and "CL SINK" in svg
    assert "Sink size TBA. Sink provided by plumber. We will deliver to you. Cut sink hole after sink is received; sink centerline 19&quot; from left edge." in svg
    assert "sink size TBA" not in svg          # no cutout size or position is implied
    assert "stroke-dasharray=\"0.08,0.06\"" not in svg
    assert "location TBD" not in svg
    q = job_260709()
    assert q.tops[0].ends == "LR" and q.tops[0].sink_x == 19.0


def test_sink_x_round_trips_through_the_form():
    from cabgen.ssquote import form_to_quote, quote_to_form
    q = form_to_quote(quote_to_form(job_260709()))
    assert q.tops[0].sink_x == 19.0 and q.tops[1].sink == "none"
    f = quote_to_form(job_260709())
    f.pop("t1_sink_x")
    f["t1_cab_off"], f["t1_cab_w"] = "1", "36"
    assert form_to_quote(f).tops[0].sink_x == 19.0
