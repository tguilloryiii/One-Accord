from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.timezone import localdate
from django.views.decorators.http import require_POST
from rest_framework import generics, serializers
from rest_framework.response import Response

from records.services import get_sheet
from .models import Profile, Event
from .services import workspace_for


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ["display_name", "job_title", "department", "email", "phone", "location", "about"]
        widgets = {"about": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        if not owner:
            del self.fields["job_title"], self.fields["department"]


def directory(team, term=""):
    profiles = {p.user_id: p for p in team.profiles.all()}
    people = []
    for member in team.members.filter(is_active=True).order_by("username"):
        profile = profiles.get(member.pk) or Profile(workspace=team, user=member)
        profile.user = member
        if any(term.casefold() in value.casefold() for value in
               (profile.name, member.username, profile.department, profile.job_title)):
            people.append(profile)
    return sorted(people, key=lambda p: p.name.casefold())


def profile_for(team, pk):
    member = get_object_or_404(team.members.filter(is_active=True), pk=pk)
    return team.profiles.filter(user=member).first() or Profile(workspace=team, user=member)


def links(profile):
    if not profile.pk:
        return []
    return profile.records.filter(sheet__database__workspace=profile.workspace).select_related(
        "sheet__database").order_by("sheet__name", "title")


@login_required
def people(request, team_id):
    team = workspace_for(request.user, team_id)
    term = request.GET.get("q", "").strip()[:100]
    return render(request, "people.html", {"team": team, "people": directory(team, term), "q": term})


@login_required
def person(request, team_id, pk):
    team = workspace_for(request.user, team_id)
    profile = profile_for(team, pk)
    owner = team.owner_id == request.user.pk
    editable = owner or pk == request.user.pk
    if request.method == "POST" or "edit" in request.GET:
        if not editable:
            raise PermissionDenied
        if request.method == "POST":
            profile, _ = Profile.objects.get_or_create(workspace=team, user_id=pk)
        form = ProfileForm(request.POST if request.method == "POST" else None, instance=profile, owner=owner)
        if form.is_valid():
            form.save(commit=False)
            profile.save(update_fields=list(form.fields))
            return redirect("person", team_id, pk)
        return render(request, "edit_profile.html", {"form": form, "team": team, "profile": profile})
    tasks = team.tasks.filter(assignee_id=pk)
    pending = tasks.exclude(status="done")
    activity = Event.objects.filter(task__workspace=team, author_id=pk).select_related("task").order_by("-pk")[:8]
    return render(request, "person.html", {
        "team": team, "profile": profile, "editable": editable, "links": links(profile),
        "pending": pending.order_by("due", "pk"), "completed": tasks.filter(status="done").order_by("-pk"),
        "late": pending.filter(due__lt=localdate()).count(), "activity": activity,
    })


@login_required
@require_POST
@transaction.atomic
def link_person(request, team_id, sheet_id, entry_id, action):
    sheet = get_sheet(request.user, team_id, sheet_id)
    team = sheet.database.workspace
    if team.owner_id != request.user.pk:
        raise PermissionDenied
    entry = get_object_or_404(sheet.entries, pk=entry_id)
    pk = forms.IntegerField(min_value=1, max_value=2**63 - 1)
    try:
        member_id = pk.clean(request.POST.get("member"))
    except forms.ValidationError:
        raise PermissionDenied
    member = get_object_or_404(team.members.filter(is_active=True), pk=member_id)
    if action == "link":
        profile, _ = team.profiles.get_or_create(user=member)
        profile.records.add(entry)
    elif action == "unlink":
        profile = get_object_or_404(team.profiles, user=member)
        profile.records.remove(entry)
    else:
        raise PermissionDenied
    return redirect("record", team_id, sheet_id, entry_id)


class ProfileData(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username")

    class Meta:
        model = Profile
        fields = ["user", "username", "display_name", "job_title", "department",
                  "email", "phone", "location", "about"]


class PersonData(ProfileData):
    record_ids = serializers.SerializerMethodField()

    def get_record_ids(self, obj) -> list[int]:
        return [entry.pk for entry in links(obj)]

    class Meta(ProfileData.Meta):
        fields = ProfileData.Meta.fields + ["record_ids"]


class PeopleAPI(generics.ListAPIView):
    serializer_class = ProfileData
    queryset = Profile.objects.none()

    def list(self, request, team_id):
        team = workspace_for(request.user, team_id)
        return Response(self.get_serializer(directory(team), many=True).data)


class PersonAPI(generics.RetrieveAPIView):
    serializer_class = PersonData
    queryset = Profile.objects.none()

    def get_object(self):
        team = workspace_for(self.request.user, self.kwargs["team_id"])
        return profile_for(team, self.kwargs["pk"])
