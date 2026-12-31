from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from rest_framework import generics, serializers
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from accord.services import workspace_for
from .models import Database, Sheet, Field, Entry
from .services import get_sheet, save_record, columns_for, writable


class FieldData(serializers.ModelSerializer):
    key = serializers.ReadOnlyField()

    class Meta:
        model = Field
        fields = ["id", "key", "name", "kind", "required", "options", "target", "position", "hint"]


class SheetData(serializers.ModelSerializer):
    fields = FieldData(many=True, read_only=True)

    class Meta:
        model = Sheet
        fields = ["id", "name", "title", "fields"]


class DatabaseData(serializers.ModelSerializer):
    sheets = SheetData(many=True, read_only=True)

    class Meta:
        model = Database
        fields = ["id", "name", "writable", "sheets"]


class Catalog(generics.ListAPIView):
    queryset = Database.objects.none()
    serializer_class = DatabaseData

    def get_queryset(self):
        team = workspace_for(self.request.user, self.kwargs["team_id"])
        return team.databases.prefetch_related("sheets__fields")


class EntryData(serializers.ModelSerializer):
    values = serializers.DictField()
    version = serializers.IntegerField(required=False)

    class Meta:
        model = Entry
        fields = ["id", "title", "values", "version", "updated_by", "modified"]
        read_only_fields = ["updated_by", "modified"]

    def validate_values(self, values):
        if any(type(v) not in (int, str) for v in values.values()):
            raise serializers.ValidationError("Use strings or integer record IDs.")
        return values


class Page(PageNumberPagination):
    page_size = 50


class BaseRecords(generics.GenericAPIView):
    queryset = Entry.objects.none()
    serializer_class = EntryData

    def get_queryset(self):
        return get_sheet(self.request.user, self.kwargs["team_id"], self.kwargs["sheet_id"]).entries.order_by("pk")

    def write(self, request, pk=None):
        sheet = get_sheet(request.user, self.kwargs["team_id"], self.kwargs["sheet_id"])
        if not writable(request.user, sheet):
            raise PermissionDenied
        if pk is not None:
            get_object_or_404(sheet.entries, pk=pk)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if set(data["values"]) - (set(columns_for(sheet)) - {"title"}):
            raise serializers.ValidationError("Unknown field key.")
        form, row = save_record(request.user, sheet, {
            **data["values"], "title": data["title"], "version": data.get("version")
        }, pk)
        if not row:
            return Response(form.errors, status=409 if form.non_field_errors() else 400)
        return Response(self.get_serializer(row).data, status=201 if pk is None else 200)


class Records(BaseRecords, generics.ListAPIView):
    pagination_class = Page

    def post(self, request, **kwargs):
        return self.write(request)


class Record(BaseRecords, generics.RetrieveAPIView):
    def put(self, request, **kwargs):
        return self.write(request, kwargs["pk"])
