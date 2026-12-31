from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from accord.models import Workspace
from .models import Database, Sheet, Field
from .sample import seed


class DatabaseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.member, cls.other = [User.objects.create_user(n) for n in ["alex", "sam", "kim"]]
        cls.team = Workspace.objects.create(name="Sales", owner=cls.owner)
        cls.team.members.add(cls.owner, cls.member)
        cls.sheet = seed(cls.team, cls.owner)
        cls.db = cls.sheet.database
        cls.root = f"/w/{cls.team.pk}/databases/"
        cls.path = cls.root + f"tables/{cls.sheet.pk}/"
        cls.catalog = f"/api/v1/workspaces/{cls.team.pk}/databases/"
        cls.api = cls.catalog + f"tables/{cls.sheet.pk}/records/"
        cls.link, cls.amount, cls.stage = cls.sheet.fields.all()
        cls.customer = cls.link.target.entries.first()
        cls.row = cls.sheet.entries.first()

    def setUp(self):
        self.client.force_login(self.owner)

    def test_create_and_design(self):
        self.assertContains(self.client.get(self.root), "Customer directory")
        self.client.post(self.root, {"name": "Inventory", "writable": "on"})
        db = self.team.databases.get(name="Inventory")
        url = self.root + f"{db.pk}/"
        self.assertContains(self.client.get(url), "New table")
        self.client.post(url, {"name": "Assets", "title": "Asset name"})
        sheet = db.sheets.get()
        path = self.root + f"tables/{sheet.pk}/"
        data = {"name": "Purchased", "kind": "date", "position": 3, "required": "on"}
        self.assertContains(self.client.get(path + "design/"), "Form preview")
        self.assertEqual(self.client.post(path + "design/", data).status_code, 302)
        field = sheet.fields.get()
        self.assertContains(self.client.post(path + "new/", {"title": "Laptop"}), "required")
        self.client.post(path + "new/", {"title": "Laptop", field.key: "2026-04-04"})
        self.assertContains(self.client.get(path), "2026-04-04")
        self.assertContains(self.client.get(path + f"design/{field.pk}/"), "Purchased")
        self.client.post(path + f"design/{field.pk}/", {**data, "name": "Purchase date"})
        self.assertContains(self.client.get(path), "Purchase date")
        self.assertContains(self.client.post(path + "design/", data), "Fill this field")

    def test_links_and_queries(self):
        url = self.root + f"tables/{self.link.target_id}/records/{self.customer.pk}/"
        self.assertContains(self.client.get(url), "Office chairs")
        self.assertNotContains(self.client.get(url), "Lighting")
        query = self.sheet.queries.get()
        report = self.client.get(self.path, {"query": query.pk, "report": 1})
        self.assertContains(report, "1250")
        self.assertNotContains(report, "Office chairs")
        self.assertContains(self.client.get(self.path), "2210.50")
        report = self.client.get(self.path, {"group": self.link.key, "report": 1})
        self.assertContains(report, "Records by Customer")
        self.assertContains(report, "2 of 3")
        self.assertContains(report, "1890")
        self.assertContains(self.client.get(self.path, {"q": "North Pier"}), "Lighting")
        args = {"column": self.amount.key, "op": "gt", "value": "500", "sort": self.amount.key,
                "show": ["title", self.amount.key], "name": "Large"}
        self.assertEqual(self.client.post(self.path, args).status_code, 302)
        saved = self.sheet.queries.get(name="Large")
        csv = self.client.get(self.path, {"query": saved.pk, "csv": 1}).content.decode()
        self.assertEqual(csv.splitlines(), ["Order,Amount", "Office chairs,640", "Desks,1250"])
        self.client.post(self.path + f"queries/{saved.pk}/remove/")
        self.assertFalse(self.sheet.queries.filter(pk=saved.pk).exists())

    def test_csv_atomic_and_safe(self):
        header = "Order,Customer,Amount,Status\n"
        row = f"=1+1,{self.customer.pk},10,Paid\n"
        def upload(text):
            return self.client.post(self.path, {"upload": 1, "file": SimpleUploadedFile("demo.csv", text.encode())})
        self.assertContains(upload(header + row + "Invalid,99999,oops,Wrong"), "Row 3")
        self.assertEqual(self.sheet.entries.count(), 3)
        self.assertEqual(upload(header + row).status_code, 302)
        self.assertContains(self.client.get(self.path, {"csv": 1}), "'=1+1")

    def test_api_and_stale_writes(self):
        db = self.client.get(self.catalog).json()[0]
        self.assertEqual(len(db["sheets"]), 2)
        self.assertEqual(self.client.get(self.api).json()["count"], 3)
        url = self.api + f"{self.row.pk}/"
        values = {"title": "New", "values": {self.link.key: self.customer.pk, self.amount.key: "12.00"}}
        self.assertEqual(self.client.post(self.api, values, content_type="application/json").status_code, 201)
        values["version"] = 1
        self.assertEqual(self.client.put(url, values, content_type="application/json").status_code, 200)
        self.assertEqual(self.client.put(url, values, content_type="application/json").status_code, 409)
        self.assertEqual(self.client.get(url).json()["version"], 2)
        self.assertContains(self.client.post(self.path + f"records/{self.row.pk}/",
                            {"title": "Stale", **values["values"], "version": 1}), "Reload")

    def test_read_only(self):
        self.client.post(self.root + f"{self.db.pk}/?settings=1", {"name": self.db.name})
        self.client.force_login(self.member)
        self.assertContains(self.client.get(self.path), "View only")
        self.assertEqual(self.client.get(self.path + "design/").status_code, 403)
        self.assertEqual(self.client.post(self.path + "new/", {}).status_code, 403)
        self.assertEqual(self.client.post(self.path, {"upload": 1}).status_code, 403)
        self.assertEqual(self.client.post(self.api, {}).status_code, 403)
        self.assertEqual(self.client.post(self.path, {"name": "My query"}).status_code, 403)

    def test_tenant_boundaries(self):
        other = Workspace.objects.create(name="Private", owner=self.other)
        other.members.add(self.other)
        foreign = seed(other, self.other)
        invalid = {"title": "Mismatch", self.link.key: foreign.fields.first().target.entries.first().pk,
                   self.amount.key: "1"}
        self.assertContains(self.client.post(self.path + "new/", invalid), "Select a valid choice")
        second = Database.objects.create(name="Separate", workspace=self.team)
        target = Sheet.objects.create(database=second, name="Restricted")
        response = self.client.post(self.path + "design/", {"name": "Test", "kind": "link",
                                    "target": target.pk, "position": 5})
        self.assertContains(response, "Select a valid choice")
        self.client.force_login(self.other)
        for url in [self.root, self.path, self.path + "?csv=1", self.api, self.catalog]:
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(f"/w/{other.pk}/databases/tables/{self.sheet.pk}/").status_code, 404)
