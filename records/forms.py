from datetime import date
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError

from .models import Database, Sheet, Field


class DatabaseForm(forms.ModelForm):
    class Meta:
        model = Database
        fields = ["name", "writable"]


class SheetForm(forms.ModelForm):
    class Meta:
        model = Sheet
        fields = ["name", "title"]


class FieldForm(forms.ModelForm):
    class Meta:
        model = Field
        fields = ["name", "kind", "options", "target", "required", "position", "hint"]

    def __init__(self, sheet, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.sheet = sheet
        self.fields["target"].queryset = sheet.database.sheets.exclude(pk=sheet.pk)
        if self.instance.pk:
            for key in ("kind", "target", "options"):
                self.fields[key].disabled = True

    def clean(self):
        data = super().clean()
        name = data.get("name", "")
        if name.casefold() == self.sheet.title.casefold() or self.sheet.fields.exclude(
                pk=self.instance.pk).filter(name__iexact=name).exists():
            self.add_error("name", "Each field needs a distinct name.")
        if data.get("kind") == "link":
            if not data.get("target"):
                self.add_error("target", "Choose a table in this database.")
        else:
            data["target"] = None
        if data.get("kind") == "choice":
            choices = [x.strip() for x in data.get("options", "").split(",") if x.strip()]
            if not choices or len(set(choices)) != len(choices):
                self.add_error("options", "Enter distinct dropdown options.")
            data["options"] = ",".join(choices)
        else:
            data["options"] = ""
        if data.get("required") and (not self.instance.pk or not self.instance.required):
            if any(not values.get(self.instance.key) for values in self.sheet.entries.values_list("values", flat=True)):
                self.add_error("required", "Fill this field on every existing record before requiring it.")
        return data


def input_for(field):
    common = dict(label=field.name, required=field.required, help_text=field.hint)
    if field.kind == "number":
        return forms.DecimalField(max_digits=18, decimal_places=4, **common)
    if field.kind == "date":
        return forms.DateField(widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"), **common)
    if field.kind == "email":
        return forms.EmailField(**common)
    if field.kind == "choice":
        return forms.ChoiceField(choices=[("", "—")] + [(v, v) for v in field.options.split(",")], **common)
    if field.kind == "link":
        return forms.ModelChoiceField(queryset=field.sheet.database.sheets.get(pk=field.target_id).entries.order_by("title"), **common)
    return forms.CharField(max_length=2000, **common)


class RecordForm(forms.Form):
    def __init__(self, sheet, *args, entry=None, **kwargs):
        initial = {"title": entry.title, **entry.values, "version": entry.version} if entry else {}
        super().__init__(*args, initial=initial, **kwargs)
        self.fields["title"] = forms.CharField(label=sheet.title, max_length=160)
        for field in sheet.fields.all():
            self.fields[field.key] = input_for(field)
        if entry:
            self.fields["version"] = forms.IntegerField(widget=forms.HiddenInput)

    def payload(self):
        values = {}
        for key, value in self.cleaned_data.items():
            if key.startswith("f") and value not in (None, ""):
                values[key] = value.pk if hasattr(value, "pk") else str(value)
        return {"title": self.cleaned_data["title"], "values": values}


def number(value):
    result = Decimal(value)
    if not result.is_finite():
        raise ValueError
    return result


class Criteria(forms.Form):
    q = forms.CharField(label="Search all fields", max_length=160, required=False)
    column = forms.ChoiceField(label="Filter field")
    op = forms.ChoiceField(label="Condition", choices=[
        ("contains", "Contains"), ("eq", "Equals"), ("gt", "After / greater than"),
        ("lt", "Before / less than"), ("empty", "Is empty")])
    value = forms.CharField(max_length=160, required=False)
    sort = forms.ChoiceField(label="Sort by")
    desc = forms.BooleanField(label="Descending", required=False)
    group = forms.ChoiceField(label="Group report by", required=False)
    show = forms.MultipleChoiceField(label="Visible fields (none selects all)", required=False,
                                     widget=forms.CheckboxSelectMultiple)

    def __init__(self, columns, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.columns = columns
        choices = [(key, name) for key, (name, _) in columns.items()]
        for key in ("column", "sort", "show"):
            self.fields[key].choices = choices
        self.fields["group"].choices = [("", "No grouping")] + choices

    def clean(self):
        data = super().clean()
        value = data.get("value")
        if not value or data.get("op") in ("empty", "contains"):
            return data
        kind = self.columns.get(data.get("column"), ("", ""))[1]
        try:
            if kind == "date":
                date.fromisoformat(value)
            if kind == "number":
                number(value)
        except (ValueError, ArithmeticError):
            raise ValidationError("Enter a valid number or a date in YYYY-MM-DD format.")
        return data
