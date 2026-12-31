from django.conf import settings
from django.db import models


class Named(models.Model):
    name = models.CharField(max_length=64)

    class Meta:
        abstract = True
        ordering = ["pk"]

    def __str__(self):
        return self.name


class Database(Named):
    workspace = models.ForeignKey("accord.Workspace", on_delete=models.CASCADE, related_name="databases")
    writable = models.BooleanField(default=True, verbose_name="Allow members to add and edit records")

    class Meta(Named.Meta):
        unique_together = ("workspace", "name")


class Sheet(Named):
    database = models.ForeignKey(Database, on_delete=models.CASCADE, related_name="sheets")
    title = models.CharField(max_length=64, default="Name", verbose_name="First field (required text)")

    class Meta(Named.Meta):
        unique_together = ("database", "name")


class Field(Named):
    TYPES = [("text", "Text"), ("number", "Number"), ("date", "Date"),
             ("email", "Email"), ("choice", "Dropdown"), ("link", "Linked record")]
    sheet = models.ForeignKey(Sheet, on_delete=models.CASCADE, related_name="fields")
    kind = models.CharField(max_length=10, choices=TYPES)
    required = models.BooleanField(default=False)
    position = models.PositiveSmallIntegerField(default=10, verbose_name="Display order")
    hint = models.CharField(max_length=120, blank=True, verbose_name="Form instructions")
    options = models.CharField(max_length=500, blank=True, verbose_name="Dropdown options (comma separated)")
    target = models.ForeignKey(Sheet, blank=True, null=True, on_delete=models.RESTRICT,
                               related_name="incoming", verbose_name="Linked table")

    class Meta(Named.Meta):
        ordering = ["position", "pk"]
        unique_together = ("sheet", "name")

    @property
    def key(self) -> str:
        return f"f{self.pk}"


class Entry(models.Model):
    sheet = models.ForeignKey(Sheet, on_delete=models.CASCADE, related_name="entries")
    title = models.CharField(max_length=160)
    values = models.JSONField(default=dict)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    modified = models.DateTimeField(auto_now=True)
    version = models.PositiveIntegerField(default=1)

    def __str__(self):
        return f"{self.title} (#{self.pk})"


class Query(Named):
    sheet = models.ForeignKey(Sheet, on_delete=models.CASCADE, related_name="queries")
    criteria = models.JSONField(default=dict)

    class Meta(Named.Meta):
        unique_together = ("sheet", "name")
