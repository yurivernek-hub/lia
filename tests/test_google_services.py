import unittest
import base64
from email.parser import BytesParser
from email import policy
from unittest.mock import patch

import google_services
import oauth_connections


class GoogleServicesTests(unittest.TestCase):
    @patch("google_services._get")
    def test_gmail_returns_message_headers_and_snippet(self, get):
        get.side_effect = [
            {"messages": [{"id": "m1"}]},
            {"snippet": "Hello", "payload": {"mimeType": "text/plain", "body": {
                "data": "SGVsbG8gZnJvbSB0aGUgZW1haWwgYm9keSE"}, "headers": [
                {"name": "From", "value": "a@example.com"},
                {"name": "Subject", "value": "Hi"},
            ]}},
        ]
        result = google_services.query_google("Gmail", "from:a@example.com")
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["messages"][0]["subject"], "Hi")
        self.assertEqual(result["messages"][0]["snippet"], "Hello")
        self.assertEqual(result["messages"][0]["body"], "Hello from the email body!")

    @patch("google_services.oauth.google_content", return_value=b"Example document content")
    @patch("google_services._get")
    def test_calendar_limits_days_and_maps_events(self, get, _content):
        get.return_value = {"items": [{"summary": "Class", "start": {"date": "2026-12-23"}}]}
        result = google_services.query_google("Google Calendar", days=99)
        self.assertEqual(result["events"][0]["summary"], "Class")
        self.assertEqual(get.call_args.args[0], "Google Calendar")
        self.assertIn("timeMin", get.call_args.args[2])

    @patch("google_services.oauth.google_content", return_value=b"Drive file body")
    @patch("google_services._get")
    def test_drive_reads_document_content(self, get, _content):
        get.return_value = {"files": [{"id": "f1", "name": "Notes",
                                       "mimeType": "application/vnd.google-apps.document"}]}
        result = google_services.query_google("Google Drive", "Notes")
        self.assertEqual(result["files"][0]["name"], "Notes")
        self.assertEqual(result["files"][0]["content"], "Drive file body")
        self.assertIn("fields", get.call_args.args[2])

    @patch("google_services._get")
    def test_classroom_includes_assignment_and_announcement_text(self, get):
        get.side_effect = [
            {"courses": [{"id": "c1", "name": "Physics"}]},
            {"courseWork": [{"title": "Homework", "description": "Read chapter 2"}]},
            {"announcements": [{"text": "Lab moved to Friday"}]},
        ]
        result = google_services.query_google("Google Classroom", "Physics")
        self.assertEqual(result["courses"][0]["coursework"][0]["description"], "Read chapter 2")
        self.assertEqual(result["courses"][0]["announcements"][0]["text"], "Lab moved to Friday")

    @patch("google_services._get")
    def test_classroom_keeps_accessible_sections_when_one_is_denied(self, get):
        get.side_effect = [
            {"courses": [{"id": "c1", "name": "Physics"}]},
            oauth_connections.ConnectionError("Access denied."),
            {"announcements": [{"text": "Lab moved to Friday"}]},
        ]
        result = google_services.query_google("Google Classroom")
        course = result["courses"][0]
        self.assertEqual(course["coursework"], [])
        self.assertEqual(course["coursework_error"], "Access denied.")
        self.assertEqual(course["announcements"][0]["text"], "Lab moved to Friday")

    def test_unknown_service_is_rejected(self):
        with self.assertRaises(oauth_connections.ConnectionError):
            google_services.query_google("Google Photos")

    def test_content_scopes_are_read_only(self):
        self.assertIn("drive.readonly", oauth_connections.SERVICES["Google Drive"].scope)
        self.assertIn("classroom.coursework.me.readonly", oauth_connections.SERVICES["Google Classroom"].scope)
        self.assertIn("classroom.announcements.readonly", oauth_connections.SERVICES["Google Classroom"].scope)

    @patch("google_services.oauth.google_post", return_value={"id": "sent-1"})
    @patch("google_services._get", return_value={"emailAddress": "lia-user@example.com"})
    def test_send_email_builds_plain_text_message_and_resolves_myself(self, get, post):
        result = google_services.send_gmail("myself", "Test subject", "Test body")
        self.assertTrue(result["success"])
        self.assertEqual(result["message_id"], "sent-1")
        self.assertEqual(get.call_count, 1)
        raw = post.call_args.args[2]["raw"]
        message = BytesParser(policy=policy.default).parsebytes(
            base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
        )
        self.assertEqual(message["To"], "lia-user@example.com")
        self.assertEqual(message["Subject"], "Test subject")
        self.assertEqual(message.get_content().strip(), "Test body")

    def test_send_email_rejects_header_injection(self):
        with self.assertRaises(oauth_connections.ConnectionError):
            google_services.send_gmail("user@example.com", "Hello\nBcc: bad@example.com", "Body")


if __name__ == "__main__":
    unittest.main()
