"""Read-only Google content access used by Lia's conversational tools."""
import base64
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import parseaddr
from html.parser import HTMLParser
from urllib.parse import urlencode

import oauth_connections as oauth

_TEXT_LIMIT = 3500


def _get(service, base, params):
    return oauth.google_request(service, base + "?" + urlencode(params, doseq=True))


class _TextFromHtml(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "head"}:
            self.hidden += 1
        elif tag in {"br", "p", "div", "li", "tr"} and not self.hidden:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "head"} and self.hidden:
            self.hidden -= 1
        elif tag in {"p", "div", "li", "tr"} and not self.hidden:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def _decode_data(value):
    if not value:
        return ""
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except (ValueError, TypeError):
        return ""
    return raw.decode("utf-8", errors="replace")


def _message_body(payload):
    plain, html = [], []

    def visit(part):
        mime = part.get("mimeType", "")
        data = _decode_data(part.get("body", {}).get("data"))
        if data and mime == "text/plain":
            plain.append(data)
        elif data and mime == "text/html":
            html.append(data)
        for child in part.get("parts", []):
            visit(child)

    visit(payload or {})
    body = "\n".join(plain).strip()
    if not body and html:
        parser = _TextFromHtml()
        parser.feed("\n".join(html))
        body = " ".join(" ".join(parser.parts).split())
    return body[:_TEXT_LIMIT]


def _drive_text(file_id, mime_type):
    base = f"https://www.googleapis.com/drive/v3/files/{file_id}"
    if mime_type == "application/vnd.google-apps.document":
        output_type = "text/plain"
        raw = oauth.google_content("Google Drive", base + "/export?" + urlencode({"mimeType": output_type}),
                                   max_bytes=1_000_000)
    elif mime_type == "application/vnd.google-apps.spreadsheet":
        output_type = "text/csv"
        raw = oauth.google_content("Google Drive", base + "/export?" + urlencode({"mimeType": output_type}),
                                   max_bytes=1_000_000)
    elif mime_type in {"text/plain", "text/csv", "text/markdown", "application/json"}:
        raw = oauth.google_content("Google Drive", base + "?alt=media", max_bytes=1_000_000)
    else:
        return ""
    return raw.decode("utf-8", errors="replace")[:_TEXT_LIMIT]


def _drive_file(item, include_content=True):
    result = {"name": item.get("name", ""), "mimeType": item.get("mimeType", ""),
              "modifiedTime": item.get("modifiedTime", "")}
    if include_content:
        try:
            result["content"] = _drive_text(item["id"], item.get("mimeType", ""))
        except (KeyError, oauth.ConnectionError) as error:
            result["content_error"] = str(error)
    return result


def _classroom_materials(course_id, materials):
    result = []
    for material in (materials or [])[:3]:
        if material.get("driveFile", {}).get("driveFile", {}).get("id"):
            file = material["driveFile"]["driveFile"]
            item = {"title": file.get("title", "Drive material"), "type": "Drive"}
            try:
                detail = _get("Google Drive", f"https://www.googleapis.com/drive/v3/files/{file['id']}",
                              {"fields": "id,name,mimeType,modifiedTime"})
                item["content"] = _drive_file(detail).get("content", "")
            except oauth.ConnectionError as error:
                item["content_error"] = str(error)
            result.append(item)
        elif material.get("link", {}).get("url"):
            link = material["link"]
            result.append({"title": link.get("title", "Linked material"), "type": "Link", "url": link["url"]})
        elif material.get("youtubeVideo"):
            result.append({"title": material["youtubeVideo"].get("title", "YouTube video"), "type": "YouTube"})
    return result


def query_google(service, query="", days=7, limit=5):
    """Fetch bounded, relevant content from an authorized Google service."""
    query = (query or "").strip()[:200]
    limit = max(1, min(int(limit), 10))
    if service == "Gmail":
        params = {"maxResults": limit}
        if query:
            params["q"] = query
        result = _get("Gmail", "https://gmail.googleapis.com/gmail/v1/users/me/messages", params)
        messages = []
        for item in result.get("messages", [])[:limit]:
            detail = _get("Gmail", f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{item['id']}",
                          {"format": "full"})
            headers = {h.get("name", "").lower(): h.get("value", "")
                       for h in detail.get("payload", {}).get("headers", [])}
            messages.append({"from": headers.get("from", ""), "to": headers.get("to", ""),
                             "subject": headers.get("subject", ""), "date": headers.get("date", ""),
                             "body": _message_body(detail.get("payload", {})),
                             "snippet": detail.get("snippet", "")[:500]})
        return {"service": service, "messages": messages, "count": len(messages)}
    if service == "Google Calendar":
        days = max(1, min(int(days), 31))
        now = datetime.now(timezone.utc)
        params = {"timeMin": now.isoformat(), "timeMax": (now + timedelta(days=days)).isoformat(),
                  "singleEvents": "true", "orderBy": "startTime", "maxResults": limit}
        result = _get(service, "https://www.googleapis.com/calendar/v3/calendars/primary/events", params)
        items = [{"summary": e.get("summary", "(No title)"), "start": e.get("start", {}),
                  "end": e.get("end", {}), "location": e.get("location", ""),
                  "description": e.get("description", "")[:_TEXT_LIMIT]}
                 for e in result.get("items", [])]
        return {"service": service, "events": items, "count": len(items)}
    if service == "Google Drive":
        params = {"pageSize": limit, "orderBy": "modifiedTime desc",
                  "fields": "files(id,name,mimeType,modifiedTime,webViewLink),nextPageToken"}
        if query:
            escaped = query.replace("'", "\\'")
            params["q"] = f"name contains '{escaped}' and trashed = false"
        result = _get(service, "https://www.googleapis.com/drive/v3/files", params)
        files = [_drive_file(item) for item in result.get("files", [])[:limit]]
        return {"service": service, "files": files, "count": len(files)}
    if service == "Google Classroom":
        result = _get(service, "https://classroom.googleapis.com/v1/courses",
                      {"pageSize": limit, "courseStates": "ACTIVE"})
        courses = result.get("courses", [])[:limit]
        if query:
            courses = [c for c in courses if query.casefold() in c.get("name", "").casefold()
                       or query.casefold() in c.get("section", "").casefold()]
        items = []
        for course in courses:
            course_id = course["id"]
            entry = {"name": course.get("name", ""), "section": course.get("section", ""),
                     "description": course.get("description", "")[:_TEXT_LIMIT]}
            try:
                coursework = _get(service, f"https://classroom.googleapis.com/v1/courses/{course_id}/courseWork",
                                  {"pageSize": 3, "orderBy": "updateTime desc"}).get("courseWork", [])
                entry["coursework"] = [{"title": work.get("title", ""), "description": work.get("description", "")[:1500],
                                        "dueDate": work.get("dueDate", {}),
                                        "materials": _classroom_materials(course_id, work.get("materials", []))}
                                       for work in coursework[:3]]
            except oauth.ConnectionError as error:
                entry["coursework"] = []
                entry["coursework_error"] = str(error)
            try:
                announcements = _get(service, f"https://classroom.googleapis.com/v1/courses/{course_id}/announcements",
                                     {"pageSize": 3, "orderBy": "updateTime desc"}).get("announcements", [])
                entry["announcements"] = [{"text": post.get("text", "")[:1500],
                                           "materials": _classroom_materials(course_id, post.get("materials", []))}
                                          for post in announcements[:3]]
            except oauth.ConnectionError as error:
                entry["announcements"] = []
                entry["announcements_error"] = str(error)
            items.append(entry)
        return {"service": service, "courses": items, "count": len(items)}
    raise oauth.ConnectionError("Choose Gmail, Google Calendar, Google Classroom, or Google Drive.")


def send_gmail(to, subject, body):
    """Send one plain-text Gmail message. The caller must obtain user confirmation first."""
    to = (to or "").strip()
    subject = (subject or "").strip()
    body = (body or "").strip()
    if to.casefold() in {"me", "myself", "self"}:
        profile = _get("Gmail", "https://gmail.googleapis.com/gmail/v1/users/me/profile", {})
        to = profile.get("emailAddress", "")
    if not to or "\r" in to or "\n" in to:
        raise oauth.ConnectionError("Provide one valid email recipient.")
    display, address = parseaddr(to)
    if not address or "@" not in address or any(char.isspace() for char in address):
        raise oauth.ConnectionError("Provide one valid email recipient.")
    if not subject or "\r" in subject or "\n" in subject or len(subject) > 250:
        raise oauth.ConnectionError("Provide a subject of 1 to 250 characters.")
    if not body or len(body) > 20_000:
        raise oauth.ConnectionError("Provide a message body of 1 to 20,000 characters.")

    message = EmailMessage()
    message["To"] = address
    message["Subject"] = subject
    message.set_content(body)
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii").rstrip("=")
    result = oauth.google_post(
        "Gmail", "https://gmail.googleapis.com/gmail/v1/users/me/messages/send", {"raw": raw}
    )
    return {"success": True, "to": address, "subject": subject,
            "message_id": result.get("id", "")}
