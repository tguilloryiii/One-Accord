from django.contrib.auth.models import User
from django.test import TestCase

from records.sample import seed
from .models import Workspace, Task


class ProfileTests(TestCase):
    def setUp(self):
        self.owner, self.member, self.peer = [User.objects.create_user(x) for x in ("alex", "sam", "jo")]
        self.sales = Workspace.objects.create(name="Sales", owner=self.owner)
        self.sales.members.add(self.owner, self.member, self.peer)
        self.ops = Workspace.objects.create(name="Ops", owner=self.owner)
        self.ops.members.add(self.member, self.owner)
        self.profile = self.sales.profiles.create(user=self.member, display_name="Sam Lee", job_title="Rep")
        self.record = seed(self.sales, self.owner).entries.first()
        self.root = f"/w/{self.sales.pk}/"
        self.people = self.root + "people/"
        self.url = self.people + f"{self.member.pk}/"
        self.link = self.root + f"links/{self.record.sheet_id}/{self.record.pk}/"
        self.detail = self.root + f"databases/tables/{self.record.sheet_id}/records/{self.record.pk}/"
        self.api = f"/api/v1/workspaces/{self.sales.pk}/people/"
        self.client.force_login(self.owner)

    def test_directory_and_new_profile(self):
        self.assertContains(self.client.get(self.people, {"q": "rep"}), "Sam Lee")
        self.assertNotContains(self.client.get(self.people, {"q": "absent"}), "Sam Lee")
        self.assertEqual(len(self.client.get(self.api).json()), 3)
        url = self.people + f"{self.peer.pk}/"
        self.assertContains(self.client.get(url + "?edit=1"), "Work email")
        self.assertEqual(self.client.post(url, {"display_name": "Jo", "department": "Events"}).status_code, 302)
        self.assertContains(self.client.get(url), "Events")

    def test_member_rights(self):
        self.client.force_login(self.member)
        self.client.post(self.url, {"display_name": "Sam", "job_title": "Owner", "email": "sam@example.org"})
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.job_title, "Rep")
        self.assertEqual(self.profile.email, "sam@example.org")
        self.assertEqual(self.client.post(self.link + "link/", {"member": self.member.pk}).status_code, 403)
        self.client.force_login(self.peer)
        self.assertEqual(self.client.post(self.url, {"display_name": "Fake"}).status_code, 403)
        self.assertEqual(self.client.get(self.url + "?edit=1").status_code, 403)

    def test_bidirectional_links_and_revocation(self):
        payload = {"member": self.member.pk}
        self.client.post(self.link + "link/", payload)
        self.assertContains(self.client.get(self.detail), "Sam Lee")
        self.assertContains(self.client.get(self.detail + "?edit=1"), "Save record")
        self.assertContains(self.client.get(self.url), self.record.title)
        api = self.api + f"{self.member.pk}/"
        self.assertEqual(self.client.get(api).json()["record_ids"], [self.record.pk])
        self.client.post(self.link + "unlink/", payload)
        self.assertNotContains(self.client.get(self.url), self.record.title)
        self.client.post(self.link + "link/", payload)
        self.client.post(self.root + f"members/{self.member.pk}/remove/")
        self.assertNotContains(self.client.get(self.detail), "Sam Lee")
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.get(api).status_code, 404)
        self.client.force_login(self.member)
        for path in (self.people, self.url, self.api, api):
            self.assertEqual(self.client.get(path).status_code, 404)

    def test_workspace_scope(self):
        Task.objects.create(workspace=self.sales, assignee=self.member, title="Review quote")
        Task.objects.create(workspace=self.ops, assignee=self.member, title="Private shipment")
        self.assertContains(self.client.get(self.url), "Review quote")
        self.assertNotContains(self.client.get(self.url), "Private shipment")
        self.assertNotContains(self.client.get(f"/w/{self.ops.pk}/people/{self.member.pk}/"), "Sam Lee")
        wrong_link = self.link.replace(self.root, f"/w/{self.ops.pk}/")
        self.assertEqual(self.client.post(wrong_link + "link/", {"member": self.member.pk}).status_code, 404)
        self.assertFalse(self.profile.records.exists())
