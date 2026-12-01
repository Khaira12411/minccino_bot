import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from utils.background_task.monthly_catchlist_reset import monthly_catchlist_reset
from utils.cache.cache_list import catchlist_cache
from utils.database.catchlist_db import upsert_catchlist, upsert_catchlist_rank


class SQLiteConnection:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute(
            """
            CREATE TABLE catchlist (
                user_id BIGINT PRIMARY KEY,
                user_name TEXT NOT NULL,
                catchlist_date TEXT NOT NULL,
                catchlist_mons TEXT,
                rank_name TEXT,
                total_exp INTEGER,
                exp_needed INTEGER
            )
            """
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def execute(self, query, *args):
        params = {str(i): value for i, value in enumerate(args, 1)}
        self.db.execute(query.replace("'[]'::jsonb", "'[]'"), params)

    async def fetchrow(self, query, *args):
        params = {str(i): value for i, value in enumerate(args, 1)}
        return self.db.execute(query.replace("'[]'::jsonb", "'[]'"), params).fetchone()

    def acquire(self):
        return self


class CatchlistResetTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db_log = self.enterContext(patch("utils.database.catchlist_db.pretty_log"))
        self.enterContext(patch("utils.cache.catchlist_cache.pretty_log"))
        self.task_log = self.enterContext(
            patch("utils.background_task.monthly_catchlist_reset.pretty_log")
        )
        self.conn = SQLiteConnection()
        self.bot = SimpleNamespace(pg_pool=self.conn)
        self.conn.db.execute(
            "INSERT INTO catchlist VALUES (?, ?, ?, ?, ?, ?, ?)",
            (1, "trainer", "November", '[{"pokemon_name": "Pikachu"}]', "A", 10, 20),
        )
        self.previous_cache = catchlist_cache.copy()
        catchlist_cache.clear()
        catchlist_cache[1] = {"user_id": 1}

    def tearDown(self):
        self.conn.db.close()
        catchlist_cache.clear()
        catchlist_cache.update(self.previous_cache)

    async def test_reset_preserves_identity_and_next_rank_restores_date(self):
        await monthly_catchlist_reset(self.bot)
        row = dict(self.conn.db.execute("SELECT * FROM catchlist").fetchone())
        self.assertEqual(row, {
            "user_id": 1, "user_name": "trainer", "catchlist_date": "",
            "catchlist_mons": "[]", "rank_name": None, "total_exp": None,
            "exp_needed": None,
        })
        self.assertEqual(catchlist_cache, {})

        await upsert_catchlist_rank(self.bot, 1, "trainer", "December", "B", 3, 5)
        row = dict(self.conn.db.execute("SELECT * FROM catchlist").fetchone())
        self.assertEqual(row["catchlist_date"], "December")
        self.assertEqual(catchlist_cache[1]["catchlist_date"], "December")

        await upsert_catchlist(self.bot, 1, "trainer", "December", [], "B", 3, 5)
        row = dict(self.conn.db.execute("SELECT * FROM catchlist").fetchone())
        self.assertEqual(row["catchlist_date"], "December")

    async def test_failed_reset_keeps_cache_and_does_not_log_success(self):
        self.conn.db.execute("DROP TABLE catchlist")
        with self.assertRaises(sqlite3.OperationalError):
            await monthly_catchlist_reset(self.bot)
        self.assertEqual(catchlist_cache, {1: {"user_id": 1}})
        self.db_log.assert_called_once()
        self.task_log.assert_not_called()

    async def test_rank_update_keeps_existing_list_date(self):
        await upsert_catchlist_rank(self.bot, 1, "trainer", "December", "B", 3, 5)
        row = dict(self.conn.db.execute("SELECT * FROM catchlist").fetchone())
        self.assertEqual(row["catchlist_date"], "November")


if __name__ == "__main__":
    unittest.main()
