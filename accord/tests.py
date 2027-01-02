from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from time import monotonic, sleep
from unittest import skipUnless

from django.contrib.auth.models import User
from django.db import connection, transaction
from django.test import RequestFactory, TestCase, TransactionTestCase
from rest_framework.authtoken.models import Token

from . import services, views
from .models import Task, Workspace


class WorkflowTests(TestCase):
    def setUp(self):
        self.owner, self.worker, self.peer, self.outsider = [
            User.objects.create_user(name) for name in ("Alex", "Sam", "Jo", "Rae")
        ]
        self.client.force_login(self.owner)
        self.client.post("/", {"name": "Operations"})
        self.team = Workspace.objects.get()
        self.board = f"/w/{self.team.pk}/"
        self.api = f"/api/v1/workspaces/{self.team.pk}/tasks/"
        for member in (self.worker, self.peer):
            self.client.post(self.board, {"action": "add", "username": member.username})
        result = self.client.post(self.api, {"title": "Check quote", "assignee": self.worker.pk},
                                  content_type="application/json")
        self.assertEqual(result.status_code, 201)
        self.task = Task.objects.get()
        self.item = f"{self.api}{self.task.pk}/"
        self.detail = f"{self.board}tasks/{self.task.pk}/"

    def test_pages(self):
        for path in ("/", self.board, self.detail):
            self.assertEqual(self.client.get(path).status_code, 200)
        self.assertContains(self.client.get(self.board), "Check quote")
        self.assertNotContains(self.client.get(self.board, {"view": "mine"}), "Check quote")
        self.assertNotContains(self.client.get(self.board, {"q": "missing"}, HTTP_HX_TARGET="columns"), "<html")
        self.client.logout()
        self.assertEqual(self.client.get(self.board).status_code, 302)
        self.assertEqual(self.client.get("/login/").status_code, 200)
        self.assertEqual(self.client.get(self.api).status_code, 401)

    def test_status_and_comment(self):
        self.client.force_login(self.worker)
        self.assertEqual(self.client.post(self.detail, {"status": "active"}).status_code, 302)
        self.assertEqual(self.client.post(self.item + "events/", {"body": "Confirmed"}).status_code, 201)
        self.assertContains(self.client.get(self.detail), "Confirmed")
        self.assertEqual(self.client.post(self.item + "status/", {"status": "done"}).status_code, 200)
        self.assertEqual(self.client.get(self.item).json()["status"], "done")
        self.assertEqual(self.task.events.count(), 4)

    def test_membership(self):
        self.client.force_login(self.peer)
        self.assertEqual(self.client.post(self.item + "status/", {"status": "done"}).status_code, 403)
        self.assertEqual(self.client.post(self.board, {"action": "add", "username": "Rae"}).status_code, 403)
        self.assertEqual(self.client.post(self.api, {"title": "Bad", "assignee": self.outsider.pk}).status_code, 400)
        self.assertEqual(Task.objects.count(), 1)

    def assert_denied(self):
        for path in (self.board, self.detail, self.api, self.item, self.item + "events/"):
            self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.post(self.item + "status/", {"status": "done"}).status_code, 404)
        self.assertEqual(self.client.post(self.item + "events/", {"body": "No"}).status_code, 404)

    def test_isolation(self):
        self.client.force_login(self.outsider)
        self.assert_denied()
        self.client.post("/", {"name": "Other"})
        other = self.outsider.teams.get()
        self.assertEqual(self.client.get(f"/api/v1/workspaces/{other.pk}/tasks/{self.task.pk}/").status_code, 404)

    def test_revocation(self):
        self.client.post(f"{self.board}members/{self.worker.pk}/remove/")
        self.client.force_login(self.worker)
        self.assert_denied()

    def test_reopen_after_removal(self):
        status = self.item + "status/"
        self.assertEqual(self.client.post(status, {"status": "done"}).status_code, 200)
        self.client.post(f"{self.board}members/{self.worker.pk}/remove/")
        self.task.refresh_from_db()
        self.assertEqual(self.task.assignee, self.worker)
        self.assertEqual(self.client.post(status, {"status": "active"}).status_code, 200)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, "active")
        self.assertEqual(self.task.assignee, self.owner)
        event = self.task.events.get(kind="reassigned")
        self.assertEqual(event.author, self.owner)
        self.assertIn(self.owner.username, event.body)
        self.client.force_login(self.worker)
        self.assert_denied()

    def test_reopen_keeps_current_member(self):
        for status in ("done", "open"):
            self.assertEqual(self.client.post(self.detail, {"status": status}).status_code, 302)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, "open")
        self.assertEqual(self.task.assignee, self.worker)
        self.assertFalse(self.task.events.filter(kind="reassigned").exists())

    def test_reopen_inactive_assignee(self):
        self.client.post(self.detail, {"status": "done"})
        self.worker.is_active = False
        self.worker.save(update_fields=["is_active"])
        self.assertEqual(self.client.post(self.detail, {"status": "open"}).status_code, 302)
        self.task.refresh_from_db()
        self.assertEqual(self.task.assignee, self.owner)

    def test_token_and_schema(self):
        key = Token.objects.create(user=self.worker).key
        self.client.logout()
        for path in (self.api, "/api/v1/schema/"):
            self.assertEqual(self.client.get(path, HTTP_AUTHORIZATION=f"Token {key}").status_code, 200)

    def test_browser_create(self):
        self.client.post(self.board, {"title": "Schedule visit", "assignee": self.peer.pk})
        self.assertEqual(Task.objects.get(title="Schedule visit").events.count(), 1)


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
class AssignmentRaceTests(TransactionTestCase):
    def test_removal_waits_for_assignment_before_scanning_tasks(self):
        owner = User.objects.create_user("Alex")
        worker = User.objects.create_user("Sam")
        team = Workspace.objects.create(name="Operations", owner=owner)
        team.members.add(owner, worker)
        backend = Queue()

        def remove_member():
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    backend.put(cursor.fetchone()[0])
                request = RequestFactory().post("/")
                request.user = owner
                return views.revoke(request, team.pk, worker.pk).status_code
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                task = services.create_task(owner, team.pk, {"title": "Review", "assignee": worker})
                removal = pool.submit(remove_member)
                pid = backend.get(timeout=10)
                # Commit only once the other transaction is waiting on this one.
                deadline = monotonic() + 10
                with connection.cursor() as cursor:
                    while True:
                        cursor.execute("SELECT pg_backend_pid() = ANY(pg_blocking_pids(%s))", [pid])
                        if cursor.fetchone()[0]:
                            break
                        if removal.done():
                            self.fail(f"Removal returned {removal.result()} before assignment committed")
                        self.assertLess(monotonic(), deadline, "Removal did not wait for assignment")
                        sleep(0.01)
            self.assertEqual(removal.result(timeout=10), 302)

        task.refresh_from_db()
        self.assertEqual(task.assignee, owner)
        self.assertFalse(team.members.filter(pk=worker.pk).exists())
        self.assertEqual(task.events.filter(kind="reassigned").count(), 1)
