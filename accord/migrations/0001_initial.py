from django.conf import settings
from django.db import migrations, models


def primary_key():
    return models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")


def account():
    return models.ForeignKey(on_delete=models.PROTECT, to=settings.AUTH_USER_MODEL)


class Migration(migrations.Migration):
    initial = True
    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="Workspace", fields=[
            ("id", primary_key()),
            ("name", models.CharField(max_length=90)),
            ("members", models.ManyToManyField(related_name="teams", to=settings.AUTH_USER_MODEL)),
            ("owner", account()),
        ]),
        migrations.CreateModel(name="Task", fields=[
            ("id", primary_key()),
            ("title", models.CharField(max_length=160)),
            ("details", models.TextField(blank=True, max_length=4000)),
            ("due", models.DateField(blank=True, null=True)),
            ("status", models.CharField(choices=[("open", "Open"), ("active", "In progress"),
                                                 ("done", "Done")], default="open", max_length=12)),
            ("assignee", account()),
            ("workspace", models.ForeignKey(on_delete=models.CASCADE, related_name="tasks", to="accord.workspace")),
        ]),
        migrations.CreateModel(name="Event", fields=[
            ("id", primary_key()),
            ("created", models.DateTimeField(auto_now_add=True)),
            ("kind", models.CharField(max_length=16)),
            ("body", models.TextField(max_length=2000)),
            ("author", account()),
            ("task", models.ForeignKey(on_delete=models.CASCADE, related_name="events", to="accord.task")),
        ]),
    ]
