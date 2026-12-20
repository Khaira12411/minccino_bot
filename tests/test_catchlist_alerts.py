import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord

from utils.cache.cache_list import catchlist_cache, user_alerts_cache
from utils.listener_func import catchlist_cl_compact_listener, catchlist_cl_listener
from utils.listener_func import cl_caught, cl_caught_sz


class CatchlistAlertTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.member = SimpleNamespace(
            id=123, name="trainer", display_name="Trainer", mention="<@123>"
        )
        self.channel = SimpleNamespace(send=AsyncMock())
        self.enterContext(patch.dict(catchlist_cache, {123: {"catchlist_mons": []}}, clear=True))
        self.enterContext(patch.dict(user_alerts_cache, {}, clear=True))

    async def test_missing_list_warning_respects_alert_setting_for_both_catch_types(self):
        for module, content, embed in (
            (
                cl_caught,
                "",
                discord.Embed(description="You caught a <:mon:1> **Shieldon** with a <:ball:2> Greatball!"),
            ),
            (
                cl_caught_sz,
                "Caught <:mon:1> Shieldon with a Safari Ball! Steps taken: 1",
                None,
            ),
        ):
            for setting in (None, "off", "on", "on_no_pings"):
                with self.subTest(module=module.__name__, setting=setting):
                    user_alerts_cache.clear()
                    if setting:
                        user_alerts_cache[123] = {"catchlist": {"notify": setting}}
                    self.channel.send.reset_mock()
                    before = SimpleNamespace(id=1, channel=self.channel)
                    after = SimpleNamespace(
                        id=2, channel=self.channel, content=content,
                        embeds=[embed] if embed else [],
                    )
                    with patch.object(
                        module, "get_pokemeow_reply_or_interaction_member",
                        new=AsyncMock(return_value=self.member),
                    ):
                        listener = (
                            module.catchlist_caught_listener
                            if module is cl_caught else module.catchlist_sz_caught_listener
                        )
                        await listener(None, before, after)
                    if setting in ("on", "on_no_pings"):
                        self.channel.send.assert_awaited_once()
                        text = self.channel.send.await_args.args[0]
                        self.assertIn("missing Pokémon entries", text)
                        self.assertEqual("<@123>" in text, setting == "on")
                    else:
                        self.channel.send.assert_not_awaited()

    async def test_catch_tracking_and_notifications_respect_alert_setting(self):
        for module, catch_type, ball, content, embed in (
            (
                cl_caught, ";p", "diveball", "",
                discord.Embed(description="You caught a <:mon:1> **Shieldon** with a <:ball:2> Dive Ball!"),
            ),
            (
                cl_caught_sz, ";safarizone", "safariball",
                "Caught <:mon:1> Shieldon with a Safari Ball! Steps taken: 1", None,
            ),
        ):
            for setting in ("off", "on", "on_no_pings"):
                with self.subTest(module=module.__name__, setting=setting):
                    user_alerts_cache[123] = {"catchlist": {"notify": setting}}
                    catchlist_cache[123]["catchlist_mons"] = [{
                        "pokemon_name": "shieldon", "catch_type": catch_type,
                        "ball_type": ball, "completion": False,
                    }]
                    self.channel.send.reset_mock()
                    before = SimpleNamespace(id=1, channel=self.channel, embeds=[])
                    after = SimpleNamespace(
                        id=987654, channel=self.channel, content=content,
                        embeds=[embed] if embed else [],
                    )
                    result = SimpleNamespace(rank_data_missing=False, rank_up=True)
                    with (
                        patch.object(module, "get_pokemeow_reply_or_interaction_member", new=AsyncMock(return_value=self.member)),
                        patch.object(module, "apply_catchlist_catch", new=AsyncMock(return_value=result)) as apply_catch,
                        patch("utils.cache.catchlist_cache.is_ball_still_needed", return_value=False),
                    ):
                        try:
                            listener = (
                                module.catchlist_caught_listener
                                if module is cl_caught else module.catchlist_sz_caught_listener
                            )
                            await listener(None, before, after)
                            apply_catch.assert_awaited_once_with(None, 123, "shieldon", catch_type, ball)
                            expected = 0 if setting == "off" else (2 if module is cl_caught else 1)
                            self.assertEqual(self.channel.send.await_count, expected)
                            for call in self.channel.send.await_args_list:
                                self.assertEqual("<@123>" in call.args[0], setting == "on")
                        finally:
                            cl_caught.processed_caught_catchlist_messages.discard(after.id)
                            cl_caught_sz.processed_catchlist_sz_catches.discard((after.id, 1, "shieldon"))

    async def test_collects_catchlist_without_alert_setting(self):
        for module, compact in (
            (catchlist_cl_compact_listener, True),
            (catchlist_cl_listener, False),
        ):
            with self.subTest(compact=compact):
                module._catchlist_pages.clear()
                if compact:
                    description = (
                        "Catch the listed Pokémon with its required ball\n"
                        "✅ <:mon:1> Shieldon · <:ball:2> **Great Ball** · <:type:3> `;p` · 320 EXP"
                    )
                else:
                    description = "Catch the listed Pokémon with its required ball"
                embed = discord.Embed(title="trainer's catchlist - December 2026", description=description)
                if not compact:
                    embed.add_field(
                        name="Shieldon",
                        value="✅ <:mon:1> Shieldon from <:type:3> `;p`\n<:ball:2> **Great Ball** · 320 EXP",
                    )
                embed.set_footer(text="Page 1 / 1 · Sort: Activity (all)")
                message = SimpleNamespace(id=3, embeds=[embed], channel=self.channel)
                parser = (
                    module.parse_catchlist_cl_compact if compact
                    else module.parse_catchlist_cl_noncompact
                )
                with (
                    patch.object(module, "get_pokemeow_reply_or_interaction_member", new=AsyncMock(return_value=self.member)),
                    patch.object(module, "upsert_catchlist", new=AsyncMock()) as save,
                    patch.object(module, "build_balls_to_bring_embed", return_value=None),
                    patch.object(module, "pretty_log"),
                ):
                    try:
                        await parser(None, message)
                        save.assert_awaited_once()
                        self.assertEqual(save.await_args.kwargs["catchlist_mons"][0]["pokemon_name"], "shieldon")
                    finally:
                        module._catchlist_pages.clear()

    async def test_four_page_compact_catchlist_is_saved_after_all_pages(self):
        module = catchlist_cl_compact_listener
        module._catchlist_pages.clear()
        user_alerts_cache[123] = {"catchlist": {"notify": "off"}}
        with (
            patch.object(module, "get_pokemeow_reply_or_interaction_member", new=AsyncMock(return_value=self.member)),
            patch.object(module, "upsert_catchlist_rank", new=AsyncMock()),
            patch.object(module, "upsert_catchlist", new=AsyncMock()) as save,
            patch.object(module, "build_balls_to_bring_embed", return_value=None),
            patch.object(module, "pretty_log"),
        ):
            try:
                for page in range(1, 5):
                    rows = "\n".join(
                        f"⬜ <:mon:1> Pokemon{number} · <:ball:2> **Great Ball** · <:type:3> `;p` · 320 EXP"
                        for number in range((page - 1) * 20, page * 20)
                    )
                    embed = discord.Embed(
                        title="trainer's catchlist - December 2026",
                        description=f"Catch the listed Pokémon with its required ball\n{rows}",
                    )
                    embed.add_field(name="This month", value="61 / 80 completed")
                    embed.set_footer(text=f"Page {page} / 4 · Sort: Activity (all)")
                    message = SimpleNamespace(id=4, embeds=[embed], channel=self.channel)
                    await module.parse_catchlist_cl_compact(None, message)
                    if page < 4:
                        save.assert_not_awaited()
                save.assert_awaited_once()
                self.assertEqual(len(save.await_args.kwargs["catchlist_mons"]), 80)
            finally:
                module._catchlist_pages.clear()


if __name__ == "__main__":
    unittest.main()
