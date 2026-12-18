import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from utils.background_task import special_battle_timer_checker as checker
from utils.listener_func import special_battle_npc_listener as listener


class SpecialBattleNPCTimerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.member = SimpleNamespace(id=12, name="trainer", mention="<@12>")
        self.message = SimpleNamespace(
            channel=SimpleNamespace(id=34),
            content="<t:2000:R>",
            embeds=[SimpleNamespace(description="Try again <t:2000:R>")],
        )
        self.bot = SimpleNamespace()
        self.reply_member = self.enterContext(
            patch.object(listener, "get_pokemeow_reply_member", new_callable=AsyncMock)
        )
        self.reply_member.return_value = self.member
        self.upsert = self.enterContext(
            patch.object(listener, "upsert_special_battle_timer", new_callable=AsyncMock)
        )
        self.reaction = self.enterContext(
            patch.object(listener, "_safe_add_reaction_to_reference", new_callable=AsyncMock)
        )
        self.enterContext(patch.object(listener, "pretty_log"))

    async def test_battle_uses_each_npc_cooldown(self):
        with patch.object(listener.time, "time", return_value=1000):
            for name, expected in (("alph_scientist", 1300), ("xmas red", 2800)):
                with self.subTest(npc=name):
                    await listener.special_battle_npc_listener(self.bot, self.message, name)
                    self.upsert.assert_awaited_with(
                        self.bot, 12, str(self.member), name, expected, 34
                    )

    async def test_unknown_npc_does_not_create_timer(self):
        await listener.special_battle_npc_listener(self.bot, self.message, "unknown")
        self.upsert.assert_not_awaited()

    async def test_explicit_cooldown_timestamps_use_given_npc(self):
        with patch.object(
            listener, "fetch_ends_on_for_user_npc", new_callable=AsyncMock, return_value=None
        ):
            await listener.special_battle_npc_timer_listener(
                self.bot, self.message, "alph_scientist"
            )
            self.upsert.assert_awaited_with(
                self.bot, 12, "trainer", "alph_scientist", 2000, 34
            )
            await listener.challenge_unavailable_listener(self.bot, self.message, "xmas red")
            self.upsert.assert_awaited_with(
                self.bot, 12, "trainer", "xmas red", 2000, 34
            )

    async def test_missing_embed_description_does_not_create_timer(self):
        self.message.embeds = [SimpleNamespace(description=None)]
        await listener.challenge_unavailable_listener(self.bot, self.message, "xmas red")
        self.upsert.assert_not_awaited()

    async def test_reminders_use_each_npc_id(self):
        channel = SimpleNamespace(guild=SimpleNamespace(get_member=lambda _: self.member))
        bot = SimpleNamespace(get_channel=lambda _: channel)
        timers = [
            {"user_id": 12, "npc_name": name, "channel_id": 34}
            for name in ("alph_scientist", "xmas red")
        ]
        with (
            patch.object(checker, "fetch_due_special_battle_timers", new_callable=AsyncMock, return_value=timers),
            patch.object(checker, "remove_special_battle_timer", new_callable=AsyncMock) as remove,
            patch.object(checker, "_retry_discord_call", new_callable=AsyncMock) as send,
            patch.object(checker, "pretty_log"),
        ):
            channel.send = AsyncMock()
            await checker.special_battle_timer_checker(bot)
        self.assertEqual(
            [call.kwargs["embed"].description for call in send.await_args_list],
            [";b npc 970", ";b npc 964"],
        )
        self.assertEqual(remove.await_count, 2)


if __name__ == "__main__":
    unittest.main()
