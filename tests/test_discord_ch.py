import asyncio
import base64
import config
import io
import logging
import os
import pytest
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import tempfile
import threading
from types import SimpleNamespace

from PIL import Image
from channels import discord_ch
from core.db import create_user, find_user_by_key, get_messages, init_db, register_user_channel, save_message
from core.providers import ChatResponse
from core.session import Session
from core.strings import msg
from unittest.mock import patch


@patch("core.onboarding.detect_language", return_value="es")
def test_handle_message_onboards_an_unknown_person_instead_of_creating_a_user(mock_detect):
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        init_db(db_path)
        sessions = {}
        reply = discord_ch.handle_message(
            db_path, sessions, key="42", user_input="hola", persona="PERSONA"
        )
        assert find_user_by_key(db_path, "discord", "42") is None
        assert reply == msg("language_detected", "es", agent=config.AGENT_NAME)


@patch("channels.discord_ch.choose_role", return_value="general")
@patch("core.conversation.providers.chat", return_value=ChatResponse(content="Hola, soy Tabris"))
def test_handle_message_replies_to_a_known_person(mock_chat, mock_route):
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        init_db(db_path)
        user_id = create_user(db_path, "Carlos", "es")
        register_user_channel(db_path, user_id, "discord", "42")
        sessions = {}
        reply = discord_ch.handle_message(
            db_path, sessions, key="42", user_input="hola", persona="PERSONA"
        )
        assert reply == "Hola, soy Tabris"
        assert len(get_messages(db_path, user_id)) == 2


@patch("channels.discord_ch.choose_role", return_value="general")
@patch("core.conversation.providers.chat")
def test_rehydrated_history_carries_when_each_message_was_said(mock_chat, mock_route):
    mock_chat.return_value = ChatResponse(content="Hola, soy Tabris", tool_calls=None)
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        init_db(db_path)
        user_id = create_user(db_path, "Carlos", "es")
        register_user_channel(db_path, user_id, "discord", "42")
        old_id = save_message(db_path, user_id, "user", "mensaje viejo")
        sessions = {}
        discord_ch.handle_message(db_path, sessions, key="42", user_input="hola", persona="PERSONA")
        rehydrated = sessions[("discord", "42")].conversation_history[1]
        assert rehydrated["content"].startswith("[20")
        assert rehydrated["content"].endswith("] mensaje viejo")
        assert rehydrated["id"] == old_id


class FakeChannel:
    def __init__(self, fail_on=None):
        self.sent = []
        self.attempts = 0
        self.fail_on = fail_on
        self.typing_entered = False

    async def send(self, content):
        self.attempts += 1
        if self.attempts == self.fail_on:
            raise RuntimeError("send failed")
        self.sent.append(content)

    def typing(self):
        channel = self

        class Typing:
            async def __aenter__(self):
                channel.typing_entered = True

            async def __aexit__(self, *details):
                return False

        return Typing()


def test_run_locked_offloads_the_call_to_a_thread():
    calls = []

    def work(a, b):
        calls.append((a, b))
        return "done"

    result = asyncio.run(discord_ch._run_locked("some-key", work, "x", "y"))

    assert result == "done"
    assert calls == [("x", "y")]


def test_run_locked_serializes_calls_for_the_same_key_but_not_across_keys():
    order = []
    release_first = threading.Event()

    def first(key):
        order.append(f"{key}-start")
        release_first.wait(timeout=1)
        order.append(f"{key}-end")

    def other(key):
        order.append(f"{key}-start")
        order.append(f"{key}-end")

    async def scenario():
        blocked = asyncio.create_task(discord_ch._run_locked("alice", first, "alice"))
        await asyncio.sleep(0.05)  # let it acquire the lock and start blocking

        same_key = asyncio.create_task(discord_ch._run_locked("alice", other, "alice-2"))
        different_key = asyncio.create_task(discord_ch._run_locked("bob", other, "bob"))
        await asyncio.sleep(0.05)

        # bob doesn't wait on alice's lock; alice-2 does
        assert order == ["alice-start", "bob-start", "bob-end"]

        release_first.set()
        await asyncio.gather(blocked, same_key, different_key)

    asyncio.run(scenario())

    assert order == ["alice-start", "bob-start", "bob-end", "alice-end", "alice-2-start", "alice-2-end"]


def test_a_turn_shows_typing_while_the_work_happens():
    channel = FakeChannel()
    message = SimpleNamespace(
        author=SimpleNamespace(id=42),
        content="hola",
        channel=channel,
        flags=SimpleNamespace(voice=False),
        attachments=[],
    )
    discord_ch.db_path = ":memory:"
    discord_ch.persona = "persona"
    discord_ch.sessions = {("discord", "42"): Session(language="es")}
    with patch("channels.discord_ch.handle_message", return_value="lista"):
        asyncio.run(discord_ch.on_message(message))
    assert channel.typing_entered is True
    assert channel.sent == ["lista"]


class FakeAttachment:
    def __init__(self, duration):
        self.duration = duration
        self.filename = "voice-message.ogg"
        self.content_type = "audio/ogg"
        self.size = 1024
        self.read_calls = 0

    async def read(self):
        self.read_calls += 1
        return b"audio-bytes"


def _voice_message(channel, duration=10, is_voice=True, content=""):
    return SimpleNamespace(
        author=SimpleNamespace(id=42),
        content=content,
        channel=channel,
        flags=SimpleNamespace(voice=is_voice),
        attachments=[FakeAttachment(duration)],
    )


def _prepare_adapter():
    discord_ch.db_path = ":memory:"
    discord_ch.persona = "persona"
    discord_ch.sessions = {}


@patch("channels.discord_ch.find_user_by_key", return_value={"id": 1, "language": "es"})
@patch("channels.discord_ch.handle_message", return_value="Listo, te lo recuerdo")
@patch("channels.discord_ch.transcribe", return_value="recordame comprar café")
def test_a_voice_message_is_transcribed_and_answered(mock_transcribe, mock_handle, mock_user):
    channel = FakeChannel()
    _prepare_adapter()

    asyncio.run(discord_ch.on_message(_voice_message(channel, duration=7)))

    assert mock_handle.call_args[0][3] == "recordame comprar café"
    assert mock_transcribe.call_args[0][3] == 7
    assert channel.sent == ["🎙️ recordame comprar café\n\nListo, te lo recuerdo"]


@patch("channels.discord_ch.find_user_by_key", return_value={"id": 1, "language": "es"})
@patch("channels.discord_ch.handle_message")
@patch("channels.discord_ch.transcribe")
def test_a_voice_message_over_the_limit_is_refused_before_being_read(mock_transcribe, mock_handle, mock_user):
    channel = FakeChannel()
    _prepare_adapter()
    message = _voice_message(channel, duration=config.AUDIO_MAX_SECONDS + 1)

    asyncio.run(discord_ch.on_message(message))

    assert channel.sent == [msg("audio_too_long", "es", minutes=config.AUDIO_MAX_SECONDS // 60)]
    assert message.attachments[0].read_calls == 0
    assert mock_transcribe.called is False
    assert mock_handle.called is False


@pytest.mark.parametrize("transcript, notice", [(None, "audio_failed"), ("", "audio_no_speech")])
@patch("channels.discord_ch.find_user_by_key", return_value={"id": 1, "language": "es"})
@patch("channels.discord_ch.handle_message")
@patch("channels.discord_ch.transcribe")
def test_a_voice_message_that_yields_no_text_warns_the_user(mock_transcribe, mock_handle, mock_user, transcript, notice):
    channel = FakeChannel()
    _prepare_adapter()
    mock_transcribe.return_value = transcript

    asyncio.run(discord_ch.on_message(_voice_message(channel)))

    assert channel.sent == [msg(notice, "es")]
    assert mock_handle.called is False


@patch("channels.discord_ch.handle_message", return_value="respuesta")
@patch("channels.discord_ch.transcribe")
def test_an_audio_attachment_that_is_not_a_voice_message_takes_the_text_path(mock_transcribe, mock_handle):
    channel = FakeChannel()
    _prepare_adapter()
    discord_ch.sessions = {("discord", "42"): Session(language="es")}

    asyncio.run(discord_ch.on_message(_voice_message(channel, is_voice=False, content="mira esto")))

    assert mock_transcribe.called is False
    assert mock_handle.call_args[0][3] == "mira esto"
    assert channel.sent == ["respuesta"]


def test_a_short_reply_is_sent_as_one_message():
    channel = FakeChannel()
    delivered = asyncio.run(discord_ch.send_reply(channel, "hola", Session(language="es")))
    assert channel.sent == ["hola"]
    assert delivered is True


@patch("config.DISCORD_MESSAGE_LIMIT", 20)
def test_a_long_reply_is_sent_in_pieces_in_order():
    channel = FakeChannel()
    asyncio.run(discord_ch.send_reply(channel, "primera línea\nsegunda línea", Session(language="es")))
    assert channel.sent == ["primera línea", "segunda línea"]


@patch("config.DISCORD_MESSAGE_LIMIT", 20)
def test_a_failed_piece_stops_the_send_and_warns_the_user():
    channel = FakeChannel(fail_on=2)
    reply = "primera línea\nsegunda línea\ntercera línea"
    delivered = asyncio.run(discord_ch.send_reply(channel, reply, Session(language="es")))
    assert channel.sent == ["primera línea", msg("send_failed", "es")]
    assert delivered is False


def _jpeg(size=(4, 4)):
    buffer = io.BytesIO()
    Image.new("RGB", size, "gray").save(buffer, "JPEG")
    return buffer.getvalue()


class FakeImage:
    def __init__(self, size=1024, content_type="image/jpeg", data=None):
        self.size = size
        self.content_type = content_type
        self.data = _jpeg() if data is None else data
        self.filename = "photo.jpg"
        self.read_calls = 0

    async def read(self):
        self.read_calls += 1
        return self.data


def _image_message(channel, attachments, content=""):
    return SimpleNamespace(
        author=SimpleNamespace(id=42),
        content=content,
        channel=channel,
        flags=SimpleNamespace(voice=False),
        attachments=list(attachments),
    )


@patch("channels.discord_ch.handle_message", return_value="Veo un gato")
def test_an_image_reaches_the_core_as_a_data_url(mock_handle):
    discord_ch.db_path, discord_ch.persona, discord_ch.sessions = ":memory:", "persona", {("discord", "42"): Session(language="es")}
    photo = FakeImage(content_type="image/png")
    asyncio.run(discord_ch.on_message(_image_message(FakeChannel(), [photo], "¿qué ves?")))
    assert mock_handle.call_args[1]["images"] == ["data:image/jpeg;base64," + base64.b64encode(photo.data).decode()]


@pytest.mark.parametrize("text", ["¿qué ves?", "what do you see?"])
@patch("channels.discord_ch.handle_message", return_value="ok")
def test_an_image_over_the_size_limit_is_refused_without_being_downloaded(mock_handle, text, caplog):
    discord_ch.db_path, discord_ch.persona, discord_ch.sessions = ":memory:", "persona", {("discord", "42"): Session(language="es")}
    heavy = FakeImage(size=config.IMAGE_DOWNLOAD_MAX_BYTES + 1)
    with caplog.at_level(logging.INFO, logger="core.images"):
        asyncio.run(discord_ch.on_message(_image_message(FakeChannel(), [heavy], text)))
    assert mock_handle.call_args[1]["images"] == []
    assert mock_handle.call_args[1]["refusal"] == "image_too_large"
    assert heavy.read_calls == 0
    assert f"image refused: reason=too_large bytes={heavy.size} content_type='image/jpeg' error=-" in caplog.text
    assert "photo.jpg" not in caplog.text


@pytest.mark.parametrize("text", ["¿qué ves?", "what do you see?"])
@patch("channels.discord_ch.handle_message", return_value="ok")
def test_one_unreadable_image_refuses_the_message_and_the_next_is_not_read(mock_handle, text):
    discord_ch.db_path, discord_ch.persona, discord_ch.sessions = ":memory:", "persona", {("discord", "42"): Session(language="es")}
    broken, next_one = FakeImage(data=b"not an image"), FakeImage()
    asyncio.run(discord_ch.on_message(_image_message(FakeChannel(), [broken, next_one], text)))
    assert mock_handle.call_args[1]["images"] == []
    assert mock_handle.call_args[1]["refusal"] == "image_unreadable"
    assert next_one.read_calls == 0


@patch("channels.discord_ch.handle_message", return_value="ok")
def test_a_large_photo_reaches_the_core_reduced_off_the_event_loop(mock_handle):
    from core import images
    discord_ch.db_path, discord_ch.persona, discord_ch.sessions = ":memory:", "persona", {("discord", "42"): Session(language="es")}
    threads = []

    def spy(data, content_type):
        threads.append(threading.current_thread())
        return images.prepare_image(data, content_type)

    photo = FakeImage(data=_jpeg((3000, 2000)))
    with patch("channels.discord_ch.prepare_image", side_effect=spy):
        asyncio.run(discord_ch.on_message(_image_message(FakeChannel(), [photo], "¿qué ves?")))
    sent = mock_handle.call_args[1]["images"]
    assert len(sent) == 1
    assert sent[0].startswith("data:image/jpeg;base64,")
    reduced = Image.open(io.BytesIO(base64.b64decode(sent[0].split(",", 1)[1])))
    assert max(reduced.size) == config.IMAGE_MAX_SIDE
    assert mock_handle.call_args[1]["refusal"] is None
    assert len(threads) == 1 and threads[0] is not threading.main_thread()


@patch("channels.discord_ch.handle_message", return_value="ok")
def test_only_the_accepted_number_of_images_is_downloaded(mock_handle):
    discord_ch.db_path, discord_ch.persona, discord_ch.sessions = ":memory:", "persona", {("discord", "42"): Session(language="es")}
    sent = [FakeImage() for _ in range(config.IMAGE_MAX_COUNT + 2)]
    asyncio.run(discord_ch.on_message(_image_message(FakeChannel(), sent)))
    assert len(mock_handle.call_args[1]["images"]) == config.IMAGE_MAX_COUNT
    assert mock_handle.call_args[1]["images_seen"] == len(sent)
    assert sum(image.read_calls for image in sent) == config.IMAGE_MAX_COUNT


@pytest.mark.parametrize("text", ["¿qué ves?", "what do you see?"])
@patch("channels.discord_ch.handle_message", return_value="ok")
def test_an_oversized_image_past_the_accepted_count_does_not_refuse_the_message(mock_handle, text, caplog):
    discord_ch.db_path, discord_ch.persona, discord_ch.sessions = ":memory:", "persona", {("discord", "42"): Session(language="es")}
    extra = FakeImage(size=config.IMAGE_DOWNLOAD_MAX_BYTES + 1)
    sent = [FakeImage() for _ in range(config.IMAGE_MAX_COUNT)] + [extra]
    with caplog.at_level(logging.INFO, logger="core.images"):
        asyncio.run(discord_ch.on_message(_image_message(FakeChannel(), sent, text)))
    assert mock_handle.call_args[1]["refusal"] is None
    assert len(mock_handle.call_args[1]["images"]) == config.IMAGE_MAX_COUNT
    assert mock_handle.call_args[1]["images_seen"] == config.IMAGE_MAX_COUNT + 1
    assert extra.read_calls == 0
    assert "image refused:" not in caplog.text


@patch("channels.discord_ch.handle_message", return_value="ok")
def test_guard_an_oversized_image_among_the_accepted_ones_refuses_before_any_download(mock_handle):
    discord_ch.db_path, discord_ch.persona, discord_ch.sessions = ":memory:", "persona", {("discord", "42"): Session(language="es")}
    sent = [FakeImage() for _ in range(config.IMAGE_MAX_COUNT - 1)]
    sent += [FakeImage(size=config.IMAGE_DOWNLOAD_MAX_BYTES + 1), FakeImage()]
    asyncio.run(discord_ch.on_message(_image_message(FakeChannel(), sent)))
    assert mock_handle.call_args[1]["refusal"] == "image_too_large"
    assert mock_handle.call_args[1]["images"] == []
    assert all(image.read_calls == 0 for image in sent)


@patch("channels.discord_ch.handle_message", return_value="ok")
def test_an_attachment_that_is_not_an_image_is_not_treated_as_one(mock_handle):
    discord_ch.db_path, discord_ch.persona, discord_ch.sessions = ":memory:", "persona", {("discord", "42"): Session(language="es")}
    asyncio.run(discord_ch.on_message(_image_message(FakeChannel(), [FakeImage(content_type="application/pdf")], "mira")))
    assert mock_handle.call_args[1]["images"] == []


@pytest.mark.parametrize("refusal, language, text, sentence", [
    ("image_too_large", "es", "¿qué ves?", "Esa imagen pesa demasiado (máximo 10 MB). ¿Puedes enviarme una más liviana, por favor?"),
    ("image_too_large", "en", "what do you see?", "That image is too heavy (maximum 10 MB). Could you send me a lighter one, please?"),
    ("image_unreadable", "es", "¿qué ves?", "No pude abrir esa imagen; ¿puedes enviarla otra vez?"),
    ("image_unreadable", "en", "what do you see?", "I couldn't open that image; could you send it again?"),
])
def test_handle_message_answers_a_refused_image_in_the_users_language(refusal, language, text, sentence):
    with patch("channels.discord_ch.find_user_by_key", return_value={"id": 1, "language": language}):
        with patch("channels.discord_ch.safe_handle_turn") as mock_turn:
            reply = discord_ch.handle_message(":memory:", {}, "42", text, "persona", refusal=refusal)
    assert reply == msg(refusal, language, megabytes=config.IMAGE_DOWNLOAD_MAX_BYTES // (1024 * 1024))
    assert reply == sentence
    assert not mock_turn.called


@patch("channels.discord_ch.find_user_by_key", return_value={"id": 1, "language": "es", "timezone": "UTC"})
@patch("channels.discord_ch.get_messages", return_value=[])
@patch("channels.discord_ch.choose_role", return_value="vision")
@patch("channels.discord_ch.safe_handle_turn", return_value="Veo un gato")
def test_handle_message_says_how_many_images_it_looked_at(mock_turn, mock_role, mock_messages, mock_user):
    reply = discord_ch.handle_message(
        ":memory:", {}, "42", "", "persona", images=["data:image/jpeg;base64,AAAA"], images_seen=5
    )
    assert reply.startswith(msg("images_capped", "es", shown=1, sent=5))
    assert reply.endswith("Veo un gato")