import base64
import io
import logging
import random
import re
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from hypothesis import given, strategies as st
from PIL import Image, ImageFile

import config


def _encode(image, fmt="PNG", **options):
    buffer = io.BytesIO()
    image.save(buffer, fmt, **options)
    return buffer.getvalue()


def _noise(size, fmt="PNG"):
    pixels = random.Random(7).randbytes(size[0] * size[1] * 3)
    return _encode(Image.frombytes("RGB", size, pixels), fmt)


def _prepare(data, content_type="image/png"):
    from core.images import prepare_image
    return prepare_image(data, content_type)


def test_a_small_image_is_sent_as_received():
    data = _encode(Image.new("RGB", (40, 30), "red"))
    with patch.object(config, "IMAGE_MAX_SIDE", 64), patch.object(config, "IMAGE_MAX_BYTES", len(data) + 1):
        assert _prepare(data, "image/gif") == (data, "image/png")


@pytest.mark.parametrize("size, expected, heavy", [
    ((200, 100), (64, 32), False),
    ((100, 200), (32, 64), False),
    ((60, 60), (60, 60), True),
])
def test_a_large_or_heavy_image_is_reduced_keeping_its_proportions(size, expected, heavy, caplog):
    data = _noise(size)
    limit = len(data) - 1 if heavy else 10 * len(data)
    assert len(_encode(Image.open(io.BytesIO(data)), "JPEG", quality=85)) <= limit
    with patch.object(config, "IMAGE_MAX_SIDE", 64), patch.object(config, "IMAGE_MAX_BYTES", limit):
        with caplog.at_level(logging.INFO, logger="core.images"):
            reduced, content_type = _prepare(data)
    assert content_type == "image/jpeg"
    result = Image.open(io.BytesIO(reduced))
    assert (result.format, result.size) == ("JPEG", expected)
    before, after = "x".join(map(str, size)), "x".join(map(str, expected))
    assert f"image reduced: bytes={len(data)}->{len(reduced)} size={before}->{after}" in caplog.text


_CUT = _noise((200, 100))[:100]


def _cut_in_half(fmt):
    data = _noise((40, 30), fmt)
    cut = data[:len(data) // 2]
    assert Image.open(io.BytesIO(cut)).size == (40, 30)
    return cut


_REFUSALS = [
    (b"not an image", "unreadable", "image_unreadable", "UnidentifiedImageError", {}),
    (_CUT, "unreadable", "image_unreadable", "(?!-)[A-Za-z]+", {}),
    (_cut_in_half("PNG"), "unreadable", "image_unreadable", "(?!-)[A-Za-z]+", {}),
    (_cut_in_half("JPEG"), "unreadable", "image_unreadable", "(?!-)[A-Za-z]+", {}),
    (_encode(Image.new("RGB", (10, 10)), "BMP"), "unreadable", "image_unreadable", "UnidentifiedImageError", {}),
    (_encode(Image.new("RGB", (100, 100))), "decompression_bomb", "image_unreadable", "-", {"pixels": 6000}),
    (_encode(Image.new("RGB", (100, 100))), "decompression_bomb", "image_unreadable", "DecompressionBombError", {"pixels": 4000}),
    (_noise((200, 200)), "too_large", "image_too_large", "-", {"max_bytes": 100}),
]


@pytest.mark.parametrize("data, reason, key, error, pins", _REFUSALS,
                         ids=["text", "truncated", "truncated-small-png", "truncated-small-jpeg", "bmp", "bomb-warned", "bomb-raised", "too-heavy"])
def test_an_image_that_cannot_be_used_is_refused_and_logged(data, reason, key, error, pins, caplog):
    from core.images import ImageRefused
    with patch.object(config, "IMAGE_MAX_SIDE", 64), patch.object(config, "IMAGE_MAX_BYTES", pins.get("max_bytes", 10**7)):
        with patch.object(Image, "MAX_IMAGE_PIXELS", pins.get("pixels", Image.MAX_IMAGE_PIXELS)):
            with caplog.at_level(logging.INFO, logger="core.images"), pytest.raises(ImageRefused) as refused:
                _prepare(data)
    assert (refused.value.reason, refused.value.message_key) == (reason, key)
    lines = [r.getMessage() for r in caplog.records
             if r.name == "core.images" and r.getMessage().startswith("image refused:")]
    assert len(lines) == 1
    assert re.fullmatch(rf"image refused: reason={reason} bytes={len(data)} content_type='image/png' error={error}", lines[0])
    for fragment in (base64.b64encode(data).decode()[:16], repr(data[:16])[2:-1], data.decode("latin-1")[:12]):
        assert fragment not in caplog.text


def test_guard_a_large_photo_is_never_decoded_at_full_size():
    data = _encode(Image.new("RGB", (3000, 2000), "gray"), "JPEG")
    real_load, sizes = ImageFile.ImageFile.load, []

    def recording_load(self, *args, **kwargs):
        sizes.append(self.size)
        return real_load(self, *args, **kwargs)

    with patch.object(config, "IMAGE_MAX_SIDE", 64):
        with patch.object(ImageFile.ImageFile, "load", autospec=True, side_effect=recording_load):
            out, _ = _prepare(data, "image/jpeg")
    result = Image.open(io.BytesIO(out))
    assert (result.format, max(result.size)) == ("JPEG", 64)
    assert (3000, 2000) not in sizes


def test_guard_pillows_safety_settings_stay_at_their_defaults():
    assert Image.MAX_IMAGE_PIXELS == int(1024 * 1024 * 1024 // 4 // 3)
    assert ImageFile.LOAD_TRUNCATED_IMAGES is False


_COLOURS = {"RGB": lambda c: (c, c, c), "RGBA": lambda c: (c, c, c, c), "L": lambda c: c, "P": lambda c: c}


@given(st.integers(1, 200), st.integers(1, 200), st.sampled_from(sorted(_COLOURS)), st.integers(0, 255))
def test_any_image_comes_out_within_the_bound_with_its_proportions(width, height, mode, shade):
    data = _encode(Image.new(mode, (width, height), _COLOURS[mode](shade)))
    with patch.object(config, "IMAGE_MAX_SIDE", 64):
        out, _ = _prepare(data)
    size = Image.open(io.BytesIO(out)).size
    longest = max(width, height)
    assert max(size) <= 64
    if longest <= 64:
        assert out == data
    else:
        for side, got in zip((width, height), size):
            assert got >= 1
            assert abs(got - side * 64 / longest) <= 1


def test_two_reductions_never_decode_at_once():
    data = _encode(Image.new("RGB", (200, 100), "red"))
    real_open, real_save = Image.open, Image.Image.save
    state, counter, barrier = {"now": 0, "peak": 0}, threading.Lock(), threading.Barrier(2, timeout=0.3)
    results = []

    def slow_open(*args, **kwargs):
        with counter:
            state["now"] += 1
            state["peak"] = max(state["peak"], state["now"])
        try:
            barrier.wait()
        except threading.BrokenBarrierError:
            pass
        return real_open(*args, **kwargs)

    def slow_save(self, *args, **kwargs):
        real_save(self, *args, **kwargs)
        time.sleep(0.1)
        with counter:
            state["now"] -= 1

    workers = [threading.Thread(target=lambda: results.append(_prepare(data)[1])) for _ in range(2)]
    with patch.object(config, "IMAGE_MAX_SIDE", 64), patch("PIL.Image.open", side_effect=slow_open):
        with patch.object(Image.Image, "save", autospec=True, side_effect=slow_save):
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join()
    assert results == ["image/jpeg", "image/jpeg"]
    assert state["peak"] == 1


def test_the_image_module_never_loosens_pillows_safety_settings():
    import core.images
    source = Path(core.images.__file__).read_text()
    for forbidden in ("filterwarnings", "simplefilter", "LOAD_TRUNCATED_IMAGES", "setattr"):
        assert forbidden not in source
    assert re.search(r"MAX_IMAGE_PIXELS\s*=(?!=)", source) is None
