import sqlite3
import tempfile
import unittest
from pathlib import Path

from app import create_app


class ChatAccessTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret",
                "DATABASE": str(root / "matrimony.db"),
                "UPLOAD_FOLDER": str(root / "uploads"),
            }
        )
        self.clients = [
            self.create_account("requester@example.test", "Requester"),
            self.create_account("recipient@example.test", "Recipient"),
            self.create_account("stranger@example.test", "Stranger"),
        ]

    def tearDown(self):
        self.temp_dir.cleanup()

    def create_account(self, email, name):
        client = self.app.test_client()
        csrf = client.get("/api/auth/csrf").get_json()["csrf_token"]
        response = client.post(
            "/api/auth/register",
            headers={"X-CSRF-Token": csrf},
            json={
                "email": email,
                "password": "valid-test-password",
                "consent": True,
                "name": name,
                "gender": "Woman",
                "age": 30,
                "city": "Test City",
                "profession": "Engineer",
                "education": "",
                "religion": "",
                "maritalStatus": "Never married",
                "height": "",
                "about": "A sufficiently long test profile description.",
                "familyDetails": "",
                "partnerPreferences": "",
                "photo": "https://example.test/profile.jpg",
            },
        )
        self.assertEqual(response.status_code, 201)
        return client

    def create_pending_connection(self):
        recipient_profile_id = self.clients[1].get("/api/profiles/me").get_json()["profile"]["id"]
        csrf = self.csrf_for(self.clients[0])
        response = self.clients[0].post(
            "/api/connections",
            headers={"X-CSRF-Token": csrf},
            json={"profile_id": recipient_profile_id},
        )
        self.assertEqual(response.status_code, 201)
        return response.get_json()["request_id"]

    @staticmethod
    def csrf_for(client):
        return client.get("/api/auth/csrf").get_json()["csrf_token"]

    def update_status(self, client, request_id, status):
        return client.put(
            f"/api/connections/{request_id}",
            headers={"X-CSRF-Token": self.csrf_for(client)},
            json={"status": status},
        )

    def send_message(self, client, request_id, message):
        return client.post(
            "/api/messages",
            headers={"X-CSRF-Token": self.csrf_for(client)},
            json={"connection_id": request_id, "message": message},
        )

    def test_pending_and_rejected_connections_cannot_chat(self):
        request_id = self.create_pending_connection()

        for client in self.clients:
            self.assertEqual(client.get("/api/messages").get_json()["threads"], [])
        self.assertEqual(self.send_message(self.clients[0], request_id, "Not yet").status_code, 403)
        self.assertEqual(self.send_message(self.clients[1], request_id, "Not yet").status_code, 403)

        response = self.update_status(self.clients[1], request_id, "rejected")
        self.assertEqual(response.status_code, 200)
        for client in self.clients:
            self.assertEqual(client.get("/api/messages").get_json()["threads"], [])
        self.assertEqual(self.send_message(self.clients[0], request_id, "Still not").status_code, 403)
        self.assertEqual(self.send_message(self.clients[1], request_id, "Still not").status_code, 403)

    def test_accepted_connection_allows_both_users_and_persists_receiver(self):
        request_id = self.create_pending_connection()
        self.assertEqual(self.update_status(self.clients[1], request_id, "accepted").status_code, 200)

        requester_send = self.send_message(self.clients[0], request_id, "Hello")
        recipient_send = self.send_message(self.clients[1], request_id, "Hi there")
        self.assertEqual(requester_send.status_code, 201)
        self.assertEqual(recipient_send.status_code, 201)

        requester_threads = self.clients[0].get("/api/messages").get_json()["threads"]
        recipient_threads = self.clients[1].get("/api/messages").get_json()["threads"]
        self.assertEqual(len(requester_threads), 1)
        self.assertEqual(len(recipient_threads), 1)
        self.assertEqual(requester_threads[0]["photo"], "https://example.test/profile.jpg")
        self.assertEqual(
            [message["text"] for message in requester_threads[0]["messages"]],
            ["Hello", "Hi there"],
        )
        self.assertEqual(
            [message["mine"] for message in requester_threads[0]["messages"]],
            [True, False],
        )
        self.assertEqual(self.clients[2].get("/api/messages").get_json()["threads"], [])
        self.assertEqual(self.send_message(self.clients[2], request_id, "Intruding").status_code, 403)

        with self.app.app_context():
            from flask import current_app

            connection = sqlite3.connect(current_app.config["DATABASE"])
            try:
                messages = connection.execute(
                    """SELECT sender_user_id, receiver_user_id FROM messages
                       ORDER BY id"""
                ).fetchall()
            finally:
                connection.close()
        requester_id = self.clients[0].get("/api/auth/me").get_json()["user"]["id"]
        recipient_id = self.clients[1].get("/api/auth/me").get_json()["user"]["id"]
        self.assertEqual(messages, [(requester_id, recipient_id), (recipient_id, requester_id)])

    def test_existing_message_rows_get_their_receiver_backfilled(self):
            root = Path(self.temp_dir.name) / "legacy"
            root.mkdir()
            database_path = root / "matrimony.db"
            connection = sqlite3.connect(database_path)
            try:
                connection.executescript(
                    """
                    CREATE TABLE users (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                        password_hash TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );
                    INSERT INTO users (id, email, password_hash, created_at)
                    VALUES (1, 'sender@example.test', 'hash', '2026-01-01');
                    INSERT INTO users (id, email, password_hash, created_at)
                    VALUES (2, 'receiver@example.test', 'hash', '2026-01-01');
                    CREATE TABLE connection_requests (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        requester_user_id INTEGER NOT NULL,
                        recipient_user_id INTEGER NOT NULL,
                        status TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    INSERT INTO connection_requests
                        (id, requester_user_id, recipient_user_id, status, created_at, updated_at)
                    VALUES (1, 1, 2, 'accepted', '2026-01-01', '2026-01-01');
                    CREATE TABLE messages (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        connection_id INTEGER NOT NULL,
                        sender_user_id INTEGER NOT NULL,
                        body TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );
                    INSERT INTO messages (connection_id, sender_user_id, body, created_at)
                    VALUES (1, 1, 'A saved message', '2026-01-01');
                    """
                )
            finally:
                connection.close()

            legacy_app = create_app(
                {
                    "TESTING": True,
                    "SECRET_KEY": "test-secret",
                    "DATABASE": str(database_path),
                    "UPLOAD_FOLDER": str(root / "uploads"),
                }
            )
            with legacy_app.app_context():
                from flask import current_app

                connection = sqlite3.connect(current_app.config["DATABASE"])
                try:
                    row = connection.execute(
                        "SELECT sender_user_id, receiver_user_id FROM messages"
                    ).fetchone()
                finally:
                    connection.close()
            self.assertEqual(row, (1, 2))


if __name__ == "__main__":
    unittest.main()
