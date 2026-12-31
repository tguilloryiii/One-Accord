from django.contrib.auth.models import User
from django.db import models


class Workspace(models.Model):
    name = models.CharField(max_length=90)
    owner = models.ForeignKey(User, on_delete=models.PROTECT)
    members = models.ManyToManyField(User, related_name="teams")

    def __str__(self):
        return self.name


class Task(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="tasks")
    title = models.CharField(max_length=160)
    details = models.TextField(blank=True, max_length=4000)
    assignee = models.ForeignKey(User, on_delete=models.PROTECT)
    due = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, default="open", choices=[
        ("open", "Open"), ("active", "In progress"), ("done", "Done")
    ])


class Event(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="events")
    author = models.ForeignKey(User, on_delete=models.PROTECT)
    created = models.DateTimeField(auto_now_add=True)
    kind = models.CharField(max_length=16)
    body = models.TextField(max_length=2000)
