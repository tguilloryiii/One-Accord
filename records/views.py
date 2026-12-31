import csv
from decimal import Decimal
from urllib.parse import urlencode

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accord.services import workspace_for
from .forms import Criteria, DatabaseForm, SheetForm, FieldForm, RecordForm
from .services import columns_for, results, export_csv, import_csv, get_sheet, save_record, writable


def owner_only(team, user):
    if team.owner_id != user.pk:
        raise PermissionDenied


def save_named(form, parent, relation):
    if not form.is_valid():
        return False
    setattr(form.instance, relation, parent)
    try:
        with transaction.atomic():
            form.save()
    except IntegrityError:
        form.add_error("name", "This name is already in use.")
        return False
    return True


@login_required
def databases(request, team_id, db_id=None):
    team = workspace_for(request.user, team_id)
    db = get_object_or_404(team.databases, pk=db_id) if db_id else None
    editing = db and request.GET.get("settings") == "1"
    if request.method == "POST" or editing:
        owner_only(team, request.user)
    data = request.POST if request.method == "POST" else None
    if db and not editing:
        form = SheetForm(data)
        if save_named(form, db, "database"):
            return redirect("design", team_id, form.instance.pk)
    else:
        form = DatabaseForm(data, instance=db)
        if save_named(form, team, "workspace"):
            return redirect("database", team_id, form.instance.pk)
    return render(request, "records/catalog.html", {
        "team": team, "db": db, "editing": editing, "form": form,
        "items": db.sheets.annotate(total=Count("entries")) if db else team.databases.annotate(total=Count("sheets")),
    })


@login_required
@transaction.atomic
def design(request, team_id, sheet_id, field_id=None):
    sheet = get_sheet(request.user, team_id, sheet_id)
    team = sheet.database.workspace
    owner_only(team, request.user)
    if request.method == "POST":
        sheet = sheet.database.sheets.select_for_update().get(pk=sheet.pk)
    field = get_object_or_404(sheet.fields, pk=field_id) if field_id else None
    form = FieldForm(sheet, request.POST if request.method == "POST" else None, instance=field)
    if save_named(form, sheet, "sheet"):
        return redirect("design", team_id, sheet_id)
    return render(request, "records/design.html", {
        "team": team, "db": sheet.database, "sheet": sheet, "field": field, "form": form,
        "fields": sheet.fields.select_related("target"), "preview": RecordForm(sheet),
    })


@login_required
def record(request, team_id, sheet_id, pk=None):
    sheet = get_sheet(request.user, team_id, sheet_id)
    can_write = writable(request.user, sheet)
    if not can_write and (not pk or request.method == "POST"):
        raise PermissionDenied
    entry = get_object_or_404(sheet.entries, pk=pk) if pk else None
    if request.method == "POST":
        form, saved = save_record(request.user, sheet, request.POST, pk)
        if saved:
            return redirect("grid", team_id, sheet_id)
    else:
        form = RecordForm(sheet, entry=entry)
    if not can_write:
        for field in form.fields.values():
            field.disabled = True
    related = []
    if entry:
        for field in sheet.incoming.filter(sheet__database=sheet.database).select_related("sheet"):
            matches = field.sheet.entries.filter(**{"values__" + field.key: entry.pk})
            related.append((field, matches.order_by("title")))
    team = sheet.database.workspace
    details, linked, available = [], [], []
    editing = not entry or request.method == "POST" or (can_write and "edit" in request.GET)
    if entry:
        members = team.members.filter(is_active=True)
        linked = entry.profiles.filter(workspace=team, user__in=members).select_related("user")
        if team.owner_id == request.user.pk:
            available = members.exclude(pk__in=linked.values("user_id")).order_by("username")
        if not editing:
            details.append((sheet.title, entry.title, None))
            for field in sheet.fields.all():
                value = entry.values.get(field.key)
                ref = None
                if field.kind == "link" and value:
                    ref = sheet.database.sheets.get(pk=field.target_id).entries.filter(pk=value).first()
                details.append((field.name, value, ref))
    return render(request, "records/record.html", {
        "editing": editing, "details": details, "linked": linked, "available": available,
        "team": sheet.database.workspace, "db": sheet.database, "sheet": sheet, "entry": entry,
        "form": form, "related": related, "can_write": can_write,
    })


class SaveQuery(forms.Form):
    name = forms.CharField(max_length=64, label="Query name")


@login_required
def grid(request, team_id, sheet_id):
    sheet = get_sheet(request.user, team_id, sheet_id)
    team = sheet.database.workspace
    columns = columns_for(sheet)
    defaults = {"column": "title", "op": "contains", "sort": "title"}
    source = request.POST if request.method == "POST" else request.GET
    args = source.copy()
    for key, value in defaults.items():
        args.setdefault(key, value)
    query = None
    if source.get("query"):
        if not source["query"].isascii() or not source["query"].isdigit() or len(source["query"]) > 18:
            raise Http404
        query = get_object_or_404(sheet.queries, pk=source["query"])
        args = query.criteria
    form = Criteria(columns, args)
    save = SaveQuery()
    error = ""
    if request.method == "POST":
        if "upload" in source:
            if not writable(request.user, sheet):
                raise PermissionDenied
            try:
                import_csv(request.user, sheet, request.FILES.get("file"))
                return redirect("grid", team_id, sheet_id)
            except (ValidationError, UnicodeError, csv.Error) as exc:
                error = " ".join(exc.messages) if isinstance(exc, ValidationError) else "Invalid UTF-8 CSV."
        else:
            owner_only(team, request.user)
            save = SaveQuery(request.POST)
            if form.is_valid() and save.is_valid():
                saved, created = sheet.queries.get_or_create(name=save.cleaned_data["name"],
                                                            defaults={"criteria": form.cleaned_data})
                if created:
                    return redirect(reverse("grid", args=[team_id, sheet_id]) + f"?query={saved.pk}")
                save.add_error("name", "Choose a different name.")
    valid = form.is_valid()
    criteria = form.cleaned_data if valid else {}
    rows = results(sheet, columns, criteria) if valid else []
    visible = {k: v for k, v in columns.items() if not criteria.get("show") or k in criteria["show"]}
    if valid and "csv" in request.GET:
        return export_csv(rows, visible)
    report = "report" in request.GET and valid
    page = Paginator(rows, 50).get_page(request.GET.get("page"))
    display = [(item, [(data.get(key, ""), refs.get(key)) for key in visible])
               for item, data, refs in (rows if report else page.object_list)]
    totals = [(name, sum((Decimal(data.get(k, "0")) for _, data, _ in rows), Decimal(0)))
              for k, (name, kind) in visible.items() if kind == "number"]
    group = criteria.get("group")
    groups = {}
    if report and group:
        for _, data, _ in rows:
            label = data.get(group, "") or "—"
            bucket = groups.setdefault(label, {"count": 0, "sums": {}})
            bucket["count"] += 1
            for key, (name, kind) in visible.items():
                if kind == "number":
                    bucket["sums"][name] = bucket["sums"].get(name, Decimal(0)) + Decimal(data.get(key, "0"))
    params = urlencode({k: v for k, v in criteria.items() if v}, doseq=True)
    return render(request, "records/grid.html", {
        "team": team, "db": sheet.database, "sheet": sheet, "query": query,
        "form": form, "save": save, "display": display, "page": page, "params": params,
        "visible": visible.values(), "totals": totals, "report": report, "error": error,
        "can_write": writable(request.user, sheet), "valid": valid,
        "groups": groups, "group_label": columns[group][0] if group else "",
    })


@login_required
@require_POST
def remove_query(request, team_id, sheet_id, pk):
    sheet = get_sheet(request.user, team_id, sheet_id)
    owner_only(sheet.database.workspace, request.user)
    get_object_or_404(sheet.queries, pk=pk).delete()
    return redirect("grid", team_id, sheet_id)
