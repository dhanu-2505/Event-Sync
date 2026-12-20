import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import create_app


app = create_app()
app.config["WTF_CSRF_ENABLED"] = False
client = app.test_client()
login = client.post(
    "/login/checker",
    data={"email": "checker@eventsync.test", "password": "Checker@123"},
)
response = client.get("/checker/dashboard")
html = response.get_data(as_text=True)

print("LOGIN", login.status_code)
print("DASHBOARD", response.status_code)
print("EVENT_SELECTOR_START")
start = html.find('name="event_id"')
print(html[start:start + 900])
