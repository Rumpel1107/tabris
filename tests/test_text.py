import pytest
from hypothesis import given, strategies as st

from core.text import drop_unverifiable_links, split_message, untraceable_urls

LINKS = ["https://example.com/news", "https://ejemplo.org/noticias", "http://EXAMPLE.com/news/", "https://example.com/news?page=2"]
FRAGMENTS = st.one_of(
    st.text(max_size=12),
    st.sampled_from(LINKS),
    st.sampled_from(["\n", "\n\n", "- ", "1. ", " ", "**", ".", "#top"]),
)


def test_short_text_stays_whole():
    assert split_message("hola", 2000) == ["hola"]


def test_cuts_at_the_last_line_break():
    assert split_message("primera línea\nsegunda línea", 20) == ["primera línea", "segunda línea"]


def test_cuts_at_the_last_space_when_there_is_no_line_break():
    assert split_message("uno dos tres cuatro", 12) == ["uno dos tres", "cuatro"]


def test_cuts_hard_when_there_is_no_separator():
    assert split_message("a" * 25, 10) == ["a" * 10, "a" * 10, "a" * 5]


READ = "https://example.com/uno"
INVENTED = "https://news.ycombinator.com/item?id="


@pytest.mark.parametrize("reply, gone", [
    # a bullet list, the shape a reply full of sources actually takes
    (f"Aquí tienes dos:\n\n- Lo que sí leí {READ}\n- Lo que no {INVENTED}\n", "Lo que no"),
    # a numbered list
    (f"Here are two:\n\n1. What I read {READ}\n2. What I did not {INVENTED}\n", "What I did not"),
    # loose paragraphs: the whole paragraph goes, since a sentence has no reliable end
    (f"Un artículo real, en {READ}\n\nY este otro, en {INVENTED}, que describo de memoria.", "de memoria"),
])
def test_a_block_whose_link_cannot_be_traced_is_dropped_whole(reply, gone):
    cleaned, dropped = drop_unverifiable_links(reply, {READ})
    assert dropped == 1
    assert gone not in cleaned
    assert INVENTED not in cleaned
    assert READ in cleaned


@pytest.mark.parametrize("written", [
    "https://EXAMPLE.com/uno",       # the host is not case-sensitive
    "https://example.com/uno/",      # a trailing slash is the same page
    "https://example.com/uno#hoy",   # a fragment never reaches the server
    "**https://example.com/uno**",   # a link the model wrote in bold
])
def test_a_link_that_was_read_survives_being_written_differently(written):
    cleaned, dropped = drop_unverifiable_links(f"- Mira esto {written}", {READ})
    assert dropped == 0
    assert written in cleaned


def test_the_same_address_encoded_and_decoded_is_one_address():
    read = "https://es.wikipedia.org/wiki/Zúrich"
    written = "https://es.wikipedia.org/wiki/Z%C3%BArich"
    cleaned, dropped = drop_unverifiable_links(f"- Sobre la ciudad {written}", {read})
    assert dropped == 0
    assert written in cleaned


def test_two_blocks_removed_side_by_side_are_counted_as_two():
    reply = f"- Uno {INVENTED}\n- Otro {INVENTED}2\n- El bueno {READ}"
    cleaned, dropped = drop_unverifiable_links(reply, {READ})
    # the log line is the only visibility a silent removal has, so it counts blocks and not spans
    assert dropped == 2
    assert cleaned == f"- El bueno {READ}"


def test_an_invented_variant_of_a_real_link_is_not_taken_for_it():
    # the case that started this: the shape of a real address with the part that identifies it missing
    real = "https://news.ycombinator.com/item?id=41293884"
    cleaned, dropped = drop_unverifiable_links(f"- Un artículo {INVENTED}", {real})
    assert dropped == 1
    assert cleaned.strip() == ""


def test_a_reply_without_links_is_returned_untouched():
    reply = "Son las 3 de la tarde en New York."
    assert drop_unverifiable_links(reply, set()) == (reply, 0)


@pytest.mark.parametrize("limit", [50, 200, 2000])
def test_no_piece_exceeds_the_limit(limit):
    text = "\n\n".join(f"Párrafo {n} con varias palabras dentro." * 20 for n in range(10))
    assert all(len(piece) <= limit for piece in split_message(text, limit))


@given(text=st.text(), limit=st.integers(min_value=1, max_value=40))
def test_any_text_splits_into_pieces_within_the_limit_losing_only_whitespace(text, limit):
    pieces = split_message(text, limit)
    assert all(0 < len(piece) <= limit for piece in pieces)
    assert "".join("".join(pieces).split()) == "".join(text.split())


@given(reply=st.lists(FRAGMENTS, max_size=14).map("".join), allowed=st.sets(st.sampled_from(LINKS)))
def test_no_link_outside_the_allowed_ones_survives_in_any_reply(reply, allowed):
    kept, _ = drop_unverifiable_links(reply, allowed)
    assert untraceable_urls(kept, allowed) == []
