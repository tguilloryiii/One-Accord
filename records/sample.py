from .models import Database, Sheet, Field
from .services import save_record


def seed(team, user):
    db = Database.objects.create(workspace=team, name="Customer directory")
    customers = Sheet.objects.create(database=db, name="Customers", title="Company")
    email = Field.objects.create(sheet=customers, name="Contact email", kind="email")
    orders = Sheet.objects.create(database=db, name="Orders", title="Order")
    company = Field.objects.create(sheet=orders, name="Customer", kind="link", target=customers, required=True)
    amount = Field.objects.create(sheet=orders, name="Amount", kind="number", required=True)
    stage = Field.objects.create(sheet=orders, name="Status", kind="choice", options="Quote,Confirmed,Paid")
    for name, address, items in [
        ("Oak & Maple", "hello@oak.example", [("Office chairs", "640", "Paid"), ("Desks", "1250", "Quote")]),
        ("North Pier", "orders@pier.example", [("Lighting", "320.50", "Confirmed")]),
    ]:
        _, customer = save_record(user, customers, {"title": name, email.key: address})
        for title, price, status in items:
            save_record(user, orders, {"title": title, company.key: customer.pk,
                                        amount.key: price, stage.key: status})
    orders.queries.create(name="Open quotes", criteria={
        "column": stage.key, "op": "eq", "value": "Quote", "sort": amount.key, "desc": True,
    })
    return orders
