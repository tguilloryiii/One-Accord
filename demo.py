"""Start One Accord on loopback with disposable, synthetic data."""
import os
import secrets
import sys
import webbrowser
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from wsgiref.simple_server import make_server


def run(folder, check):
    os.environ["ACCORD_DEV"] = "1"
    os.environ["DJANGO_SETTINGS_MODULE"] = "accord.settings"
    os.environ["ACCORD_HOSTS"] = "127.0.0.1"
    os.environ.pop("PGHOST", None)
    import django
    from django.conf import settings

    settings.DATABASES["default"]["NAME"] = Path(folder) / "demo.sqlite3"
    settings.SECRET_KEY = secrets.token_urlsafe(50)
    settings.SESSION_COOKIE_NAME = "accord_demo_session"
    settings.CSRF_COOKIE_NAME = "accord_demo_csrf"
    django.setup()
    from django.contrib.auth.models import User
    from django.contrib.staticfiles.handlers import StaticFilesHandler
    from django.core.management import call_command
    from django.core.wsgi import get_wsgi_application
    from django.db import connections
    from django.test import Client
    from accord.models import Workspace
    from records.sample import seed
    from accord.services import change_status, comment, create_task

    try:
        call_command("migrate", verbosity=0, interactive=False)
        password = secrets.token_hex(5)
        alex, sam = [User.objects.create_user(name, password=password) for name in ("alex", "sam")]
        for name, titles in [
            ("Sales", ["Follow up on quote", "Prepare product demo", "Confirm discovery call"]),
            ("Operations", ["Order supplies", "Review onboarding guide", "Book training room"]),
        ]:
            team = Workspace.objects.create(name=name, owner=alex)
            team.members.add(alex, sam)
            team.profiles.create(user=alex, display_name="Alex Morgan", job_title="Team lead",
                                 department=name, email="alex@example.com")
            profile = team.profiles.create(user=sam, display_name="Sam Lee", department=name,
                                           job_title="Account manager" if name == "Sales" else "Coordinator",
                                           email="sam@example.com", location="Detroit")
            if name == "Sales":
                orders = seed(team, alex)
                profile.records.add(orders.database.sheets.get(name="Customers").entries.first())
            for i, title in enumerate(titles):
                task = create_task(alex, team.pk, {
                    "title": title, "assignee": sam if i == 1 else alex,
                    "due": date.today() + timedelta(days=(-1, 2, 0)[i]),
                })
                if i:
                    change_status(alex, team.pk, task.pk, "active" if i == 1 else "done")
                if i == 1:
                    comment(sam, team.pk, task.pk, "First draft ready for review.")
        with make_server("127.0.0.1", 0, StaticFilesHandler(get_wsgi_application())) as server:
            url = f"http://127.0.0.1:{server.server_port}/"
            if check:
                client = Client(HTTP_HOST="127.0.0.1")
                for user in (alex, sam):
                    response = client.post("/login/", {"username": user.username, "password": password}, follow=True)
                    assert b"Sales" in response.content and b"Operations" in response.content
                    assert b"Order supplies" in client.get(f"/w/{team.pk}/").content
                    board = client.get(f"/w/{orders.database.workspace_id}/databases/tables/{orders.pk}/")
                    assert b"Office chairs" in board.content and b"North Pier" in board.content
                    person = client.get(f"/w/{orders.database.workspace_id}/people/{sam.pk}/")
                    assert b"Sam Lee" in person.content and b"Oak &amp; Maple" in person.content
                    client.logout()
                print("Both demo accounts and boards passed.")
                return
            print(f"\nOne Accord demo   {url}\nOwner: alex   Member: sam\nTemporary password for both: {password}")
            print("Use sample data only. Ctrl+C stops the server. Each launch starts fresh.", flush=True)
            webbrowser.open(url)
            server.serve_forever()
    finally:
        connections.close_all()


if __name__ == "__main__":
    try:
        with TemporaryDirectory(prefix="one-accord-") as folder:
            run(folder, "--check" in sys.argv)
    except KeyboardInterrupt:
        print("Demo stopped.")
