"""Offline acceptance suite. Groq is scripted; SQL runs on a real read-only seed database."""
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from groq.types.chat import ChatCompletionMessage
from httpx import Request, Response
from groq import AuthenticationError, RateLimitError
from sqlalchemy.exc import DBAPIError

from app import agent, auth, config, db
from app.main import app
from app.safety import validate
from app.tools import dispatch
from seed_db import seed


def tool_reply(*calls):
    return ChatCompletionMessage(role="assistant", tool_calls=[
        {"type": "function", "id": "call_" + str(i), "function": {"name": name, "arguments": json.dumps(args)}}
        for i, (name, args) in enumerate(calls)])


def answer(text):
    return ChatCompletionMessage(role="assistant", content=text)


class AgentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        target = Path(cls.temp.name) / "sales.sqlite"
        seed(target)
        cls.engine = db.make_engine("sqlite:///" + target.as_posix())
        cls.replace = patch.object(db, "engine", cls.engine)
        cls.auth_db = patch.object(auth, "AUTH_DB_PATH", Path(cls.temp.name) / "auth.sqlite")
        cls.replace.start()
        cls.auth_db.start()
        cls.api = TestClient(app)
        signup_res = cls.api.post("/api/auth/signup", json={"name": "Test Analyst", "email": "analyst@example.com", "password": "password123"})
        cls.headers = {"Authorization": f"Bearer {signup_res.json()['token']}"}

    @classmethod
    def tearDownClass(cls):
        cls.api.close()
        cls.auth_db.stop()
        cls.replace.stop()
        cls.engine.dispose()
        import gc
        gc.collect()
        try:
            cls.temp.cleanup()
        except Exception:
            pass

    def setUp(self):
        agent.reset("suite")
        key = patch.object(config, "GROQ_API_KEY", "local-test-value")
        sdk = patch.object(agent, "Groq")
        key.start()
        self.mock = sdk.start().return_value.__enter__.return_value.chat.completions.create
        self.addCleanup(key.stop)
        self.addCleanup(sdk.stop)

    def script(self, *replies):
        self.mock.side_effect = [MagicMock(choices=[MagicMock(message=r)]) for r in replies]

    def chat(self, prompt):
        return self.api.post("/api/chat", json={"session_id": "suite", "message": prompt}, headers=self.headers)

    def test_count_follow_up_and_reset(self):
        self.script(tool_reply(("list_tables", {}), ("describe_table", {"table_name":"customers"})),
                    tool_reply(("run_sql", {"query":"SELECT COUNT(*) AS n FROM customers"})),
                    answer("There are 18 customers."))
        first = self.chat("How many customers do we have?").json()
        self.assertEqual(first["rows"], [[18]])
        sent = self.mock.call_args.kwargs
        self.assertEqual(sent["messages"][-1]["role"], "tool")
        self.assertEqual(sent["messages"][-1]["tool_call_id"], "call_0")
        self.assertEqual(len(sent["tools"]), 3)
        self.assertNotIn(config.GROQ_API_KEY, str(sent))
        self.assertNotIn(str(self.engine.url), str(sent))
        self.script(tool_reply(("list_tables", {}), ("describe_table", {"table_name":"customers"})),
                    tool_reply(("run_sql", {"query":"SELECT name FROM customers WHERE state = 'Tamil Nadu'"})),
                    answer("Four customers are from Tamil Nadu."))
        follow = self.chat("Only show customers from Tamil Nadu").json()
        self.assertEqual(len(follow["rows"]), 4)
        self.assertIn("How many customers", str(self.mock.call_args.kwargs["messages"]))
        self.api.post("/api/reset", json={"session_id":"suite"}, headers=self.headers).raise_for_status()
        self.assertNotIn("suite", agent.sessions)

    def test_seed_queries_and_schema(self):
        top = dispatch("run_sql", {"query": "SELECT c.name, SUM(o.total_inr) AS spend FROM customers c JOIN orders o ON c.customer_id=o.customer_id GROUP BY c.customer_id,c.name ORDER BY spend DESC LIMIT 5"})
        self.assertEqual(len(top["rows"]), 5)
        self.assertEqual(top["rows"], sorted(top["rows"], key=lambda r: -r[1]))
        year = date.today().year
        trend = dispatch("run_sql", {"query": f"SELECT strftime('%Y-%m',order_date) AS month,SUM(total_inr) AS revenue FROM orders WHERE order_date >= '{year}-01-01' GROUP BY month ORDER BY month"})
        self.assertTrue(trend["rows"])
        self.assertIsInstance(trend["rows"][0][1], int)
        self.assertEqual(len(self.api.get("/api/schema", headers=self.headers).json()["tables"]), 4)
        desc = dispatch("describe_table", {"table_name":"orders"})
        self.assertEqual(len(desc["sample"]["rows"]), 3)
        self.assertTrue(desc["foreign_keys"])
        self.assertEqual(self.api.get("/api/health").json()["status"], "ok")

    def test_retry_and_last_success(self):
        self.script(tool_reply(("list_tables", {}), ("describe_table", {"table_name":"orders"})),
                    tool_reply(("run_sql", {"query":"SELECT wrong_name FROM orders"})),
                    tool_reply(("run_sql", {"query":"SELECT COUNT(*) FROM orders"})),
                    answer("There are 360 orders."))
        result = self.chat("Count orders").json()
        self.assertEqual(result["rows"], [[360]])
        self.assertEqual(len(result["sql_used"]), 1)
        self.assertIn("error", self.mock.call_args.kwargs["messages"][-3]["content"])

    def test_safety(self):
        for query in ["INSERT INTO orders VALUES(1,1,1,1)", "UPDATE orders SET total_inr=0", "DELETE FROM orders",
                      "DROP TABLE orders", "ALTER TABLE orders RENAME TO sales", "CREATE TABLE sales(x int)",
                      "TRUNCATE TABLE orders", "PRAGMA user_version", "ATTACH DATABASE 'other.db' AS other",
                      "SELECT 1; SELECT 2"]:
            with self.subTest(query=query), self.assertRaises(ValueError):
                validate(query, "sqlite")
        self.script(answer("I cannot modify records."))
        self.assertIn("only read", self.chat("Delete all orders").json()["answer"])
        self.assertEqual(dispatch("run_sql", {"query":"WITH t AS (SELECT * FROM orders) SELECT COUNT(*) FROM t"})["rows"], [[360]])
        with self.assertRaises(ValueError):
            dispatch("describe_table", {"table_name":"missing"})
        self.assertEqual(len(dispatch("run_sql", {"query":"SELECT order_id FROM orders"})["rows"]), 100)

    def test_provider_errors(self):
        for exc, status in [(AuthenticationError,401), (RateLimitError,429)]:
            self.mock.side_effect = exc("provider error", response=Response(status, request=Request("POST","https://example.test")), body={})
            with patch.object(agent.time, "sleep"):
                response = self.chat("Count orders")
            self.assertEqual(response.status_code, status)
            self.assertTrue(response.json()["detail"])

    def test_auth_readiness_and_security_headers(self):
        self.assertEqual(self.api.get("/api/schema").status_code, 401)
        self.assertEqual(self.api.post("/api/reset", json={"session_id": "suite"}).status_code, 401)
        login_res = self.api.post("/api/auth/login", json={"email": "analyst@example.com", "password": "password123"})
        self.assertEqual(login_res.status_code, 200)
        token = login_res.json()["token"]
        me_res = self.api.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(me_res.status_code, 200)
        self.assertEqual(me_res.json()["user"]["email"], "analyst@example.com")
        reply = self.api.get("/api/schema", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.headers["Cache-Control"], "no-store")
        self.assertEqual(reply.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(reply.headers["X-Frame-Options"], "DENY")
        self.assertEqual(reply.headers["Referrer-Policy"], "no-referrer")
        self.assertEqual(self.api.get("/api/ready").status_code, 200)
        with patch.object(config, "GROQ_API_KEY", ""):
            self.assertEqual(self.api.get("/api/ready").status_code, 503)

    def test_failed_sql_cannot_be_reported_as_an_answer(self):
        self.script(tool_reply(("list_tables", {}), ("describe_table", {"table_name":"orders"})),
                    tool_reply(("run_sql", {"query":"SELECT missing_column FROM orders"})),
                    answer("There are 149 orders."))
        result = self.chat("Count the orders").json()
        self.assertNotIn("149", result["answer"])
        self.assertEqual(result["rows"], [])

    def test_truncation_is_visible_to_both_model_and_ui(self):
        self.script(tool_reply(("list_tables", {}), ("describe_table", {"table_name":"orders"})),
                    tool_reply(("run_sql", {"query":"SELECT order_id FROM orders ORDER BY order_id"})),
                    answer("Showing the first 100 orders."))
        result = self.chat("List the orders").json()
        self.assertTrue(result["truncated"])
        self.assertTrue(json.loads(self.mock.call_args.kwargs["messages"][-1]["content"])["truncated"])
        self.assertEqual(len(result["rows"]), 100)

    def test_schema_tools_and_read_only_connection(self):
        self.assertEqual(self.api.get("/api/health").status_code, 200)
        self.assertEqual(len(self.api.get("/api/schema", headers=self.headers).json()["tables"]), 4)
        before = dispatch("describe_table", {"table_name":"orders"})
        self.assertEqual(before["primary_key"], ["order_id"])
        self.assertEqual(len(before["sample"]["rows"]), 3)
        self.assertEqual(before["foreign_keys"][0]["table"], "customers")
        with self.assertRaises(ValueError):
            dispatch("describe_table", {"table_name":"unlisted"})
        with db.read_connection() as conn, self.assertRaises(DBAPIError):
            conn.exec_driver_sql("DELETE FROM orders")
        with db.read_connection() as conn:
            self.assertEqual(conn.exec_driver_sql("SELECT COUNT(*) FROM orders").scalar_one(), 360)

    def test_tool_feedback_and_refusal(self):
        self.script(tool_reply(("list_tables", {})), answer("There are four tables."))
        result = self.chat("What tables are available?")
        self.assertEqual(result.status_code, 200)
        context = self.mock.call_args.kwargs["messages"]
        self.assertEqual(json.loads(context[-1]["content"])["tables"], ["customers","order_items","orders","products"])
        self.assertEqual(context[-1]["tool_call_id"], context[-2]["tool_calls"][0]["id"])
        self.script(tool_reply(("run_sql", {"query":"DELETE FROM orders"})), answer("I cannot delete orders."))
        refusal = self.chat("Delete all orders").json()
        self.assertIn("only read", refusal["answer"])
        self.assertEqual(refusal["sql_used"], [])
        self.api.post("/api/reset", json={"session_id":"suite"}, headers=self.headers).raise_for_status()
        self.assertNotIn("suite", agent.sessions)

    def test_deleted_user_or_users_table_invalidates_session(self):
        res = self.api.post("/api/auth/signup", json={"name": "Temp User", "email": "temp@example.com", "password": "password123"})
        self.assertEqual(res.status_code, 200)
        token = res.json()["token"]
        user_id = res.json()["user"]["id"]
        headers = {"Authorization": f"Bearer {token}"}
        self.assertEqual(self.api.get("/api/auth/me", headers=headers).status_code, 200)

        engine = auth._get_auth_engine(ensure_tables=False)
        auth.save_database_history(user_id, "postgresql", "temp.db/neondb", db_url="postgresql+psycopg2://u@temp.db/neondb")
        agent.sessions[f"{user_id}:temp@example.com:s1"] = [{"role": "user", "content": "hi"}]
        with engine.begin() as conn:
            conn.execute(auth.users_table.delete().where(auth.users_table.c.id == user_id))

        self.assertEqual(self.api.get("/api/auth/me", headers=headers).status_code, 401)
        self.assertEqual(self.api.get("/api/schema", headers=headers).status_code, 401)
        self.assertEqual(auth.list_database_history(user_id), [])
        self.assertNotIn(f"{user_id}:temp@example.com:s1", agent.sessions)

        with tempfile.TemporaryDirectory() as tmp:
            isolated_auth = Path(tmp) / "isolated_auth.sqlite"
            with patch.object(auth, "AUTH_DB_PATH", isolated_auth):
                s_res = self.api.post("/api/auth/signup", json={"name": "Drop Test", "email": "drop@example.com", "password": "password123"})
                self.assertEqual(s_res.status_code, 200)
                drop_headers = {"Authorization": f"Bearer {s_res.json()['token']}"}
                self.assertEqual(self.api.get("/api/auth/me", headers=drop_headers).status_code, 200)

                iso_engine = auth._get_auth_engine(ensure_tables=False)
                with iso_engine.begin() as conn:
                    conn.exec_driver_sql("DROP TABLE users")

                self.assertEqual(self.api.get("/api/auth/me", headers=drop_headers).status_code, 401)

                # Re-signing up with the same email after dropping users must not inherit orphaned saved_databases
                auth.save_database_history(1, "postgresql", "stale.db/neondb", db_url="postgresql+psycopg2://u@stale.db/neondb")
                re_res = self.api.post("/api/auth/signup", json={"name": "Drop Test", "email": "drop@example.com", "password": "password123"})
                self.assertEqual(re_res.status_code, 200)
                self.assertEqual(auth.list_database_history(re_res.json()["user"]["id"]), [])
                self.assertIn("created_at", re_res.json()["user"])

    def test_users_table_is_visible_in_schema_and_details(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "app.sqlite"
            con = sqlite3.connect(db_path)
            con.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT NOT NULL, password_hash TEXT NOT NULL)")
            con.execute("INSERT INTO users (email, password_hash) VALUES ('a@example.com', 'hash123')")
            con.execute("CREATE TABLE saved_databases (id INTEGER PRIMARY KEY, db_url TEXT)")
            con.commit()
            con.close()

            test_engine = db.make_engine("sqlite:///" + db_path.as_posix())
            try:
                with patch.object(db, "engine", test_engine):
                    res = self.api.get("/api/schema", headers=self.headers)
                    self.assertEqual(res.status_code, 200)
                    tables = res.json()["tables"]
                    names = [t["name"] for t in tables]
                    self.assertIn("users", names)
                    self.assertIn("saved_databases", names)
                    users_meta = next(t for t in tables if t["name"] == "users")
                    self.assertEqual(users_meta["row_count"], 1)
                    self.assertEqual(users_meta["primary_key"], ["id"])
                    self.assertEqual([c["name"] for c in users_meta["columns"]], ["id", "email", "password_hash"])
                    self.assertEqual(dispatch("list_tables", {})["tables"], ["saved_databases", "users"])
                    self.assertEqual(dispatch("run_sql", {"query": "SELECT email FROM users"})["rows"], [["a@example.com"]])
                    self.assertEqual(dispatch("run_sql", {"query": "SELECT COUNT(*) FROM saved_databases"})["rows"], [[0]])
            finally:
                test_engine.dispose()

    def test_per_user_db_isolation_and_password_sanitization(self):
        import sqlite3
        from app.main import _apply_db_password

        u1 = self.api.post("/api/auth/signup", json={"name": "Alice Co", "email": "alice@co.com", "password": "password123"})
        u2 = self.api.post("/api/auth/signup", json={"name": "Bob Co", "email": "bob@co.com", "password": "password123"})
        self.assertEqual(u1.status_code, 200)
        self.assertEqual(u2.status_code, 200)
        h1 = {"Authorization": f"Bearer {u1.json()['token']}"}
        h2 = {"Authorization": f"Bearer {u2.json()['token']}"}

        with tempfile.TemporaryDirectory() as tmp:
            db1 = Path(tmp) / "db1.sqlite"
            db2 = Path(tmp) / "db2.sqlite"
            for p, tbl in [(db1, "alice_orders"), (db2, "bob_invoices")]:
                con = sqlite3.connect(p)
                con.execute(f"CREATE TABLE {tbl} (id INTEGER PRIMARY KEY)")
                con.commit()
                con.close()

            r1 = self.api.post("/api/db/connect", json={"db_url": "sqlite:///" + db1.as_posix()}, headers=h1)
            self.assertEqual(r1.status_code, 200)
            self.assertEqual([t["name"] for t in r1.json()["tables"]], ["alice_orders"])

            r2 = self.api.post("/api/db/connect", json={"db_url": "sqlite:///" + db2.as_posix()}, headers=h2)
            self.assertEqual(r2.status_code, 200)
            self.assertEqual([t["name"] for t in r2.json()["tables"]], ["bob_invoices"])

            # Bob disconnecting must NOT disconnect Alice
            self.assertEqual(self.api.post("/api/db/disconnect", headers=h2).status_code, 200)
            alice_schema = self.api.get("/api/schema", headers=h1)
            self.assertEqual(alice_schema.status_code, 200)
            self.assertEqual([t["name"] for t in alice_schema.json()["tables"]], ["alice_orders"])
            bob_schema = self.api.get("/api/schema", headers=h2)
            self.assertFalse(bob_schema.json()["db"]["connected"])
            self.assertEqual(self.api.post("/api/db/disconnect", headers=h1).status_code, 200)

        with self.assertRaises(ValueError):
            _apply_db_password("postgresql+psycopg2://reader@db.example.com:5432/neondb", None)
        with self.assertRaises(ValueError):
            _apply_db_password("postgresql+psycopg2://reader:embedded@db.example.com:5432/neondb", None)
        with self.assertRaises(ValueError):
            _apply_db_password("postgresql+psycopg2://reader:PASSWORD@db.example.com:5432/neondb", "")
        injected = _apply_db_password("postgresql+psycopg2://reader@db.example.com:5432/neondb", "secret-pw")
        self.assertIn(":secret-pw@", injected)
        preserved = _apply_db_password("postgresql+psycopg2://reader:real-db-pw@db.example.com:5432/neondb", "user-pin")
        self.assertIn(":real-db-pw@", preserved)
        self.assertNotIn(":user-pin@", preserved)
        sanitized = auth.sanitize_db_url(injected)
        self.assertNotIn("secret-pw", sanitized)
        enc = auth._encrypt_text(sanitized)
        self.assertTrue(enc.startswith("enc:v1:"))
        self.assertEqual(auth._decrypt_text(enc), sanitized)

        # Verify 2x password mismatch on new connect and 1x password hash verification on reconnect
        mismatch = self.api.post(
            "/api/db/connect",
            json={"db_url": "postgresql+psycopg2://reader@db.example.com:5432/neondb", "password": "pw1", "verify_password": "pw2"},
            headers=h1,
        )
        self.assertEqual(mismatch.status_code, 422)
        self.assertIn("match", mismatch.json()["detail"].lower())

        u1_id = u1.json()["user"]["id"]
        auth.save_database_history(u1_id, "postgresql", "db.example.com:5432/neondb", db_url=sanitized, db_password="my-db-password")
        hist = auth.list_database_history(u1_id)
        pg_item = next(item for item in hist if item["label"] == "db.example.com:5432/neondb")
        saved_item = auth.get_saved_database(u1_id, pg_item["id"])
        self.assertTrue(saved_item["password_hash"])
        self.assertNotIn("my-db-password", saved_item["password_hash"])
        self.assertTrue(auth.verify_saved_db_password(saved_item, "my-db-password"))
        self.assertFalse(auth.verify_saved_db_password(saved_item, "wrong-password"))
        wrong_reconn = self.api.post(f"/api/db/reconnect/{pg_item['id']}", json={"password": "wrong-password"}, headers=h1)
        self.assertEqual(wrong_reconn.status_code, 422)


if __name__ == "__main__":
    unittest.main()
