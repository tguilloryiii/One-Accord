from django import forms
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.timezone import localdate
from django.views.decorators.http import require_POST

from . import services
from .models import Workspace, Task


class TeamForm(forms.ModelForm):
    class Meta:
        model = Workspace
        fields = ["name"]


class MemberForm(forms.Form):
    username = forms.CharField(max_length=150)


class TaskForm(forms.ModelForm):
    class Meta:
        model = Task
        fields = ["title", "assignee", "due", "details"]
        widgets = {"due": forms.DateInput(attrs={"type": "date"}),
                   "details": forms.Textarea(attrs={"rows": 3})}


class UpdateForm(forms.Form):
    status = forms.ChoiceField(choices=Task._meta.get_field("status").choices)


class NoteForm(forms.Form):
    body = forms.CharField(max_length=2000, label="Add a comment",
                           widget=forms.Textarea(attrs={"rows": 3}))


@login_required
def home(request):
    form = TeamForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        with transaction.atomic():
            team = form.save(commit=False)
            team.owner = request.user
            team.save()
            team.members.add(request.user)
        return redirect("board", team.pk)
    return render(request, "home.html", {"form": form, "teams": request.user.teams.order_by("name")})


@login_required
def board(request, team_id):
    team = services.workspace_for(request.user, team_id)
    form = TaskForm()
    member = MemberForm()
    if request.method == "POST":
        if request.POST.get("action") == "add":
            if team.owner_id != request.user.pk:
                raise PermissionDenied
            member = MemberForm(request.POST)
            if member.is_valid():
                account = User.objects.filter(username=member.cleaned_data["username"], is_active=True).first()
                if account:
                    team.members.add(account)
                    return redirect("board", team_id)
                member.add_error("username", "No active account with this username.")
        else:
            form = TaskForm(request.POST)
    form.fields["assignee"].queryset = team.members.filter(is_active=True).order_by("username")
    if form.is_valid():
        task = services.create_task(request.user, team_id, form.cleaned_data)
        return redirect("detail", team_id, task.pk)
    tasks = services.tasks_for(request.user, team_id)
    q = request.GET.get("q", "").strip()[:160]
    if q:
        tasks = tasks.filter(Q(title__icontains=q) | Q(assignee__username__icontains=q))
    mode = request.GET.get("view", "all")
    today = localdate()
    if mode == "mine":
        tasks = tasks.filter(assignee=request.user)
    elif mode == "late":
        tasks = tasks.exclude(status="done").filter(due__lt=today)
    columns = [(label, tasks.filter(status=value).order_by("due", "-pk"))
               for value, label in Task._meta.get_field("status").choices]
    partial = request.method == "GET" and request.headers.get("HX-Target") == "columns"
    return render(request, "columns.html" if partial else "board.html", {
        "team": team, "form": form, "member": member, "columns": columns,
        "q": q, "mode": mode, "today": today,
    })


@login_required
def detail(request, team_id, pk):
    task = get_object_or_404(services.tasks_for(request.user, team_id), pk=pk)
    update = UpdateForm(initial={"status": task.status})
    note = NoteForm()
    if request.method == "POST":
        if "status" in request.POST:
            update = UpdateForm(request.POST)
            if update.is_valid():
                services.change_status(request.user, team_id, pk, update.cleaned_data["status"])
                return redirect("detail", team_id, pk)
        else:
            note = NoteForm(request.POST)
            if note.is_valid():
                services.comment(request.user, team_id, pk, note.cleaned_data["body"])
                return redirect("detail", team_id, pk)
    return render(request, "detail.html", {
        "team": task.workspace, "task": task, "update": update, "note": note,
        "events": task.events.select_related("author").order_by("-pk"),
        "editable": services.can_update(request.user.pk, task.workspace.owner_id, task.assignee_id),
    })


@login_required
@require_POST
@transaction.atomic
def revoke(request, team_id, pk):
    team = services.workspace_for(request.user, team_id)
    if request.user.pk != team.owner_id or pk == team.owner_id:
        raise PermissionDenied
    # Wait for in-flight assignments before taking the task snapshot.
    if pk in services.lock_memberships(team, pk):
        # Lock completed assignments too, so reopening cannot race removal.
        for task in team.tasks.select_for_update().filter(assignee_id=pk).only("status"):
            if task.status == "done":
                continue
            task.assignee = team.owner
            task.save(update_fields=["assignee"])
            services.record(task, request.user, "reassigned", f"Assigned to {team.owner} after member removal")
        team.members.remove(pk)
    return redirect("board", team_id)
