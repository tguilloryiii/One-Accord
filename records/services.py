import csv
import io
from decimal import Decimal
from operator import eq, gt, lt

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404

from accord.services import workspace_for
from .forms import RecordForm, number
from .models import Entry, Sheet


def get_sheet(user, team_id, pk):
    team = workspace_for(user, team_id)
    return get_object_or_404(Sheet.objects.select_related("database", "database__workspace"),
                             pk=pk, database__workspace=team)


def writable(user, sheet):
    return sheet.database.writable or sheet.database.workspace.owner_id == user.pk


def columns_for(sheet):
    return {"title": (sheet.title, "text"), **{
        f.key: (f.name, f.kind) for f in sheet.fields.all()
    }}


@transaction.atomic
def save_record(user, sheet, data, pk=None):
    db = sheet.database.workspace.databases.select_for_update().get(pk=sheet.database_id)
    if not db.writable and db.workspace.owner_id != user.pk:
        raise PermissionDenied
    sheet = db.sheets.select_for_update().get(pk=sheet.pk)
    entry = get_object_or_404(sheet.entries.select_for_update(), pk=pk) if pk else None
    form = RecordForm(sheet, data, entry=entry)
    if not form.is_valid():
        return form, None
    if entry and form.cleaned_data["version"] != entry.version:
        form.add_error(None, "Someone edited this record. Reload before saving.")
        return form, None
    if not entry:
        entry = Entry(sheet=sheet)
    else:
        entry.version += 1
    entry.updated_by = user
    payload = form.payload()
    entry.title = payload["title"]
    entry.values = payload["values"]
    entry.save()
    return form, entry


def typed(value, kind):
    return number(value) if kind == "number" and value else value.casefold()


def results(sheet, columns, criteria):
    target_ids = set(sheet.fields.filter(kind="link").values_list("target_id", flat=True))
    targets = {(r.sheet_id, r.pk): r for r in Entry.objects.filter(
        sheet__database=sheet.database, sheet_id__in=target_ids)}
    links = {f.key: f.target_id for f in sheet.fields.all() if f.kind == "link"}
    rows = []
    key = criteria["column"]
    op = criteria["op"]
    term = criteria["value"]
    for entry in sheet.entries.order_by("pk"):
        data = {"title": entry.title, **entry.values}
        refs = {}
        for field, table in links.items():
            ref = targets.get((table, data.get(field)))
            if ref:
                refs[field] = ref
            data[field] = str(ref) if ref else ""
        if criteria["q"] and not any(criteria["q"].casefold() in v.casefold() for v in data.values()):
            continue
        val = data.get(key, "")
        if op == "empty":
            if val:
                continue
        elif term:
            if op == "contains":
                if term.casefold() not in val.casefold():
                    continue
            else:
                kind = columns[key][1]
                if not val or not {"eq": eq, "gt": gt, "lt": lt}[op](typed(val, kind), typed(term, kind)):
                    continue
        rows.append((entry, data, refs))
    sort = criteria["sort"]
    rows.sort(key=lambda r: typed(r[1].get(sort, ""), columns[sort][1]) if r[1].get(sort) else
              (Decimal(0) if columns[sort][1] == "number" else ""), reverse=criteria["desc"])
    rows.sort(key=lambda r: not r[1].get(sort))
    return rows


def csv_cell(value):
    if value.lstrip().startswith(("=", "+", "-", "@")):
        try:
            number(value)
        except (ValueError, ArithmeticError):
            return "'" + value
    return value


def export_csv(rows, visible):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="records.csv"'
    writer = csv.writer(response)
    writer.writerow([csv_cell(name) for name, _ in visible.values()])
    for _, data, refs in rows:
        writer.writerow([str(refs[key].pk) if key in refs else csv_cell(data.get(key, "")) for key in visible])
    return response


@transaction.atomic
def import_csv(user, sheet, upload):
    if not upload or upload.size > 1024 * 1024:
        raise ValidationError("Choose a UTF-8 CSV under 1 MB.")
    sheet.database.workspace.databases.select_for_update().get(pk=sheet.database_id)
    sheet = sheet.database.sheets.select_for_update().get(pk=sheet.pk)
    names = {name: key for key, (name, _) in columns_for(sheet).items()}
    reader = csv.reader(io.StringIO(upload.read().decode("utf-8-sig")), strict=True)
    headers = next(reader, [])
    if len(headers) != len(set(headers)) or set(headers) != set(names):
        raise ValidationError("Include each table field exactly once in the header.")
    count = 0
    for count, row in enumerate(reader, 1):
        if count > 500 or len(row) != len(headers):
            raise ValidationError(f"Check row {count + 1}. Limit 500 records with matching columns.")
        data = {names[h]: v for h, v in zip(headers, row)}
        form, entry = save_record(user, sheet, data)
        if not entry:
            raise ValidationError(f"Row {count + 1}: {form.errors.as_text()}")
    if not count:
        raise ValidationError("No data rows found.")
    return count
