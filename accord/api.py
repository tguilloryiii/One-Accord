from django.contrib.auth.models import User
from rest_framework import generics, serializers
from rest_framework.response import Response

from . import services
from .models import Event, Task, Workspace


class TeamData(serializers.ModelSerializer):
    class Meta:
        model = Workspace
        fields = ["id", "name", "owner", "members"]


class TaskData(serializers.ModelSerializer):
    class Meta:
        model = Task
        fields = ["id", "title", "details", "due", "assignee", "status"]
        read_only_fields = ["status"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        view = self.context.get("view")
        members = User.objects.none()
        if view and not getattr(view, "swagger_fake_view", False):
            members = services.workspace_for(view.request.user, view.kwargs["team_id"]).members.filter(is_active=True)
        self.fields["assignee"].queryset = members


class EventData(serializers.ModelSerializer):
    class Meta:
        model = Event
        fields = ["id", "author", "kind", "created", "body"]
        read_only_fields = ["author", "kind", "created"]


class StatusData(serializers.ModelSerializer):
    status = serializers.ChoiceField(choices=Task._meta.get_field("status").choices)

    class Meta:
        model = Task
        fields = ["status"]


class Teams(generics.ListAPIView):
    serializer_class = TeamData
    queryset = Workspace.objects.none()

    def get_queryset(self):
        return self.request.user.teams.prefetch_related("members").order_by("pk")


class Scoped:
    queryset = Task.objects.none()

    def get_queryset(self):
        return services.tasks_for(self.request.user, self.kwargs["team_id"])


class Tasks(Scoped, generics.ListCreateAPIView):
    serializer_class = TaskData

    def perform_create(self, serializer):
        serializer.instance = services.create_task(
            self.request.user, self.kwargs["team_id"], serializer.validated_data
        )


class Item(Scoped, generics.RetrieveAPIView):
    serializer_class = TaskData


class Status(Scoped, generics.GenericAPIView):
    serializer_class = StatusData

    def post(self, request, team_id, pk):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        task = services.change_status(request.user, team_id, pk, data.validated_data["status"])
        return Response(StatusData(task).data)


class History(generics.ListCreateAPIView):
    serializer_class = EventData
    queryset = Event.objects.none()

    def get_queryset(self):
        from django.shortcuts import get_object_or_404
        task = get_object_or_404(services.tasks_for(self.request.user, self.kwargs["team_id"]),
                                 pk=self.kwargs["pk"])
        return task.events.order_by("pk")

    def perform_create(self, serializer):
        serializer.instance = services.comment(
            self.request.user, self.kwargs["team_id"], self.kwargs["pk"], serializer.validated_data["body"]
        )
