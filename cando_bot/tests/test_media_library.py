from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.bot.media import _extract_media, _send_asset, media_targets_keyboard


def test_extracts_largest_photo_variant():
    small = SimpleNamespace(file_id="small", file_unique_id="u1", file_size=10)
    large = SimpleNamespace(file_id="large", file_unique_id="u2", file_size=20)
    message = SimpleNamespace(photo=[small, large], video=None, audio=None, document=None, voice=None, video_note=None)
    assert _extract_media(message) == ("photo", "large", "u2", None, 20, None)


def test_extracts_video_metadata():
    video = SimpleNamespace(
        file_id="video-id", file_unique_id="video-unique", mime_type="video/mp4",
        file_size=500, duration=12,
    )
    message = SimpleNamespace(photo=[], video=video, audio=None, document=None, voice=None, video_note=None)
    assert _extract_media(message) == (
        "video", "video-id", "video-unique", "video/mp4", 500, 12
    )


def test_rejects_message_without_supported_media():
    message = SimpleNamespace(photo=[], video=None, audio=None, document=None, voice=None, video_note=None)
    assert _extract_media(message) is None


@pytest.mark.asyncio
async def test_send_asset_uses_telegram_file_id_and_caption():
    bot = SimpleNamespace(send_audio=AsyncMock())
    row = {
        "media_type": "audio", "telegram_file_id": "stored-file-id",
        "title": "Lesson audio", "caption": "Listen and repeat",
    }
    await _send_asset(bot, 12345, row)
    bot.send_audio.assert_awaited_once_with(
        chat_id=12345, caption="Listen and repeat", audio="stored-file-id"
    )


@pytest.mark.asyncio
async def test_video_note_is_sent_without_caption():
    bot = SimpleNamespace(send_video_note=AsyncMock())
    row = {
        "media_type": "video_note", "telegram_file_id": "note-file",
        "title": "ignored", "caption": "ignored",
    }
    await _send_asset(bot, 987, row)
    bot.send_video_note.assert_awaited_once_with(chat_id=987, video_note="note-file")


def test_media_target_keyboard_routes_add_flow_to_target_callback():
    rows = [{"id": 7, "title": "Starter English"}]
    keyboard = media_targets_keyboard("course", rows, mode="target")
    assert keyboard.inline_keyboard[0][0].callback_data == "media:target:course:7"


def test_media_target_keyboard_keeps_list_flow_separate():
    rows = [{"id": 9, "title": "CandoPack"}]
    keyboard = media_targets_keyboard("product", rows, mode="list_target")
    assert keyboard.inline_keyboard[0][0].callback_data == "media:list_target:product:9"


def test_media_item_actions_include_preview_and_state_appropriate_toggle():
    from app.bot.media import media_item_actions_keyboard

    active = media_item_actions_keyboard("course", 12, True)
    active_callbacks = [button.callback_data for row in active.inline_keyboard for button in row]
    assert "media:preview:course:12" in active_callbacks
    assert "media:off:course:12" in active_callbacks
    assert "media:on:course:12" not in active_callbacks

    inactive = media_item_actions_keyboard("product", 18, False)
    inactive_callbacks = [button.callback_data for row in inactive.inline_keyboard for button in row]
    assert "media:preview:product:18" in inactive_callbacks
    assert "media:on:product:18" in inactive_callbacks
    assert "media:off:product:18" not in inactive_callbacks



def test_media_item_actions_include_metadata_edit():
    from app.bot.media import media_item_actions_keyboard

    keyboard = media_item_actions_keyboard("course", 31, True)
    callbacks = [button.callback_data for row in keyboard.inline_keyboard for button in row]
    assert "media:edit:course:31" in callbacks


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["blocked", "pending", "active"])
async def test_configured_media_admin_requires_active_user(monkeypatch, status):
    from app.bot import media
    session = AsyncMock()
    async def scalar(statement, params):
        assert "status='active'" in str(statement)
        assert params["tid"] == 123456
        assert params["configured_admin"] is True
        return status == "active"
    session.scalar = AsyncMock(side_effect=scalar)
    class SessionContext:
        async def __aenter__(self): return session
        async def __aexit__(self, *args): return False
    monkeypatch.setattr(media, "SessionFactory", lambda: SessionContext())
    monkeypatch.setattr(media.settings, "admin_telegram_ids", "123456")
    access = await media._is_admin(123456)
    assert access is (status == "active")
    session.scalar.assert_awaited_once()
