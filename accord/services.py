from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404

from .models import Event, Task
from .policy import can_update, status_change


def workspace_for(user, pk):
    return get_object_or_404(user.teams.all(), pk=pk)


def tasks_for(user, team_id):
    return workspace_for(user, team_id).tasks.select_related("assignee", "workspace")


def record(task, user, kind, body):
    return Event.objects.create(task=task, author=user, kind=kind, body=body)


def lock_memberships(team, *user_ids):
    # Lock only this workspace's membership rows in a consistent order.
    rows = team.members.through.objects.select_for_update().filter(
        workspace_id=team.pk, user_id__in=user_ids
    ).order_by("user_id")
    return set(rows.values_list("user_id", flat=True))


@transaction.atomic
def create_task(user, team_id, data):
    team = workspace_for(user, team_id)
    assignee_id = data["assignee"].pk
    members = lock_memberships(team, user.pk, assignee_id)
    if user.pk not in members or assignee_id not in members:
        raise PermissionDenied
    if not team.members.filter(pk=assignee_id, is_active=True).exists():
        raise PermissionDenied
    task = Task.objects.create(workspace=team, **data)
    record(task, user, "created", f"Assigned to {task.assignee}")
    return task


@transaction.atomic
def change_status(user, team_id, pk, status):
    task = get_object_or_404(tasks_for(user, team_id).select_for_update(), pk=pk)
    if not can_update(user.pk, task.workspace.owner_id, task.assignee_id):
        raise PermissionDenied
    change = status_change(task.status, status)
    if change:
        if task.status == "done" and not task.workspace.members.filter(
            pk=task.assignee_id, is_active=True
        ).exists():
            task.assignee = task.workspace.owner
            task.save(update_fields=["assignee"])
            record(task, user, "reassigned", f"Assigned to {task.assignee} on reopening")
        task.status = status
        task.save(update_fields=["status"])
        record(task, user, "status", change)
    return task


def comment(user, team_id, pk, body):
    task = get_object_or_404(tasks_for(user, team_id), pk=pk)
    return record(task, user, "comment", body)
