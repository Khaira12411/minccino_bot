import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from utils.listener_func import pokemon_timer


class PokemonTimerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.member = SimpleNamespace(
            id=123, name="trainer", display_name="Trainer", mention="<@123>"
        )
        self.channel = SimpleNamespace(send=AsyncMock())
        self.guild = SimpleNamespace(
            members=[self.member],
            get_member=lambda user_id: self.member if user_id == self.member.id else None,
        )
        self.enterContext(
            patch.dict(pokemon_timer.timer_cache, {123: {"pokemon_setting": "on"}}, clear=True)
        )
        self.enterContext(patch.dict(pokemon_timer.ready_tasks, {}, clear=True))
        self.enterContext(patch.object(pokemon_timer, "pretty_log"))
        self.enterContext(
            patch.object(
                pokemon_timer,
                "get_pokemeow_reply_or_interaction_member",
                new=AsyncMock(return_value=self.member),
            )
        )
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.delays = []

        async def sleep(delay):
            self.delays.append(delay)
            self.started.set()
            await self.release.wait()

        self.enterContext(patch.object(pokemon_timer.asyncio, "sleep", side_effect=sleep))

    async def asyncTearDown(self):
        tasks = list(pokemon_timer.ready_tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def message(self, machine=False, charges=9, wait=None):
        prefix = (
            "Your Cooldown Machine charge shortened your `;pokemon` cooldown by 50%!\n"
            f"Remaining `;pokemon` charges: {charges}\n"
            if machine else ""
        )
        if wait is not None:
            prefix = (
                "Your Cooldown Machine charge is reducing your `;pokemon` cooldown by 50%!\n"
                f"Active `;pokemon` charges: {charges}\n"
                f"Please wait {wait} second before finding another Pokemon!"
            )
        return SimpleNamespace(
            author=SimpleNamespace(id=pokemon_timer.POKEMEOW_APPLICATION_ID),
            content=prefix + "**trainer** found a wild Swablu!",
            embeds=[],
            guild=self.guild,
            channel=self.channel,
            add_reaction=AsyncMock(),
        )

    async def start_timer(self, message):
        self.started.clear()
        await pokemon_timer.detect_pokemeow_reply(message)
        await asyncio.wait_for(self.started.wait(), timeout=1)
        return pokemon_timer.ready_tasks[self.member.id]

    def machine_wait_message(self, wait=1, charges=5):
        return SimpleNamespace(
            author=SimpleNamespace(id=pokemon_timer.POKEMEOW_APPLICATION_ID),
            content="",
            embeds=[
                SimpleNamespace(
                    description=(
                        "Your Cooldown Machine charge is reducing your `;pokemon` "
                        f"cooldown by 50%! Active `;pokemon` charges: {charges}\n"
                        f"Please wait {wait} second before finding another Pokemon!"
                    )
                )
            ],
            guild=self.guild,
            channel=self.channel,
            add_reaction=AsyncMock(),
        )

    async def test_switching_between_normal_and_machine_replaces_pending_timer(self):
        normal = await self.start_timer(self.message())
        machine = await self.start_timer(self.message(machine=True))
        await normal
        self.assertTrue(normal.done())
        self.assertEqual(self.delays, [11, 5])
        self.channel.send.assert_not_awaited()

        normal_again = await self.start_timer(self.message())
        await machine
        self.assertTrue(machine.done())
        self.assertEqual(self.delays, [11, 5, 11])
        self.release.set()
        await normal_again
        self.channel.send.assert_awaited_once()

    async def test_zero_remaining_machine_charges_use_normal_cooldown(self):
        task = await self.start_timer(self.message(machine=True, charges=0))
        self.assertEqual(self.delays, [11])
        self.release.set()
        await task
        self.channel.send.assert_awaited_once()

    async def test_machine_wait_notice_replaces_existing_timer_with_announced_wait(self):
        previous = await self.start_timer(self.message())
        machine = await self.start_timer(self.machine_wait_message(wait=1))
        await previous
        self.assertTrue(previous.done())
        self.assertEqual(self.delays, [11, 1])
        self.release.set()
        await machine
        self.channel.send.assert_awaited_once()

    async def test_machine_wait_notice_with_zero_charges_uses_normal_cooldown(self):
        task = await self.start_timer(
            self.machine_wait_message(wait=1, charges=0)
        )
        self.assertEqual(self.delays, [11])
        self.release.set()
        await task

    async def test_off_setting_cancels_pending_timer_on_next_reply(self):
        previous = await self.start_timer(self.message(machine=True))
        pokemon_timer.timer_cache[self.member.id]["pokemon_setting"] = "off"
        await pokemon_timer.detect_pokemeow_reply(self.message())
        await previous
        self.channel.send.assert_not_awaited()
        self.assertEqual(self.delays, [5])


if __name__ == "__main__":
    unittest.main()
