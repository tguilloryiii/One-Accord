# One Accord

An open-source team workspace for coordinating work across roles and industries.
A sales team can track proposals, an administrative team can organize onboarding,
and a volunteer group can plan an event. Each workspace has its own roster,
three-column board, assignments, dates, comments, and activity history.

**Development preview.** Use sample data until the integration suite passes and
the deployment has had a security review. This version uses logical workspace
boundaries within one database. It does not provision VMs or run AI.

## Try the Windows demo

With Python 3.13 installed, extract the repository ZIP and double-click
**Start-Demo.cmd**. Allow internet access to PyPI on first launch. The launcher
uses a local virtual environment, starts an isolated SQLite demo on a free
loopback port and opens your browser. Sign in as **alex** (owner) or **sam**
(member) using the temporary password printed in the terminal. Open Sales,
try Overdue, assign a task to sam, then sign in as sam to update it.
Keep the terminal open. Press Ctrl+C to stop. Each launch starts fresh.
Use sample data only. For persistent work follow the setup below.

## People and record profiles

Select **People** beside a workspace. Search by name, username, job title or
department. Open **Sam Lee** in Sales to see assignments, recent task activity
and the linked Oak & Maple customer. Follow a customer to its orders or open
any record to view its profile. Choose **Edit record** to change its fields.

Members can update their own display name, work contact information, location
and bio under **My profile**. The workspace owner also manages titles,
departments and membership links from the record profile. A title grants
no permissions. Linking a person does not change access to a record.
Profile information is visible to all current members of that workspace.
Removing someone hides their profile and links. Adding them back restores
them. Existing task and record history retains account names.

## Build a database without code

Sign in as alex and select **Databases** next to Sales. Open **Customer directory**
and choose **Orders**. Select **Open quotes** for a saved query. Return to All records,
set Group report by to Customer, click Apply query and open View report.
Use the browser print dialog to save a PDF. Click a customer link in Orders to see
its record and related orders. Try changing a company name and reopening Orders.

1. A workspace owner can create a database and select whether members can edit.
   Everyone in the workspace can read and export all its tables.
2. Create a table and name its primary text field. In Design table add typed
   fields, choose labels, order, instructions and required inputs. Each table
   generates a record form. A linked field references one record in another
   table of the same database. A record can be referenced by many others.
3. Add records or import a UTF-8 CSV with every field name once in the header.
   Use ISO dates, decimal numbers, and numeric record IDs for links. Imports
   append up to 500 rows per file (1 MB). One invalid row cancels the batch.
   CSV exports cover the applied selection across pages, omit the system ID
   and escape formula-like text. They are intended for spreadsheets, not backups.
4. Search across fields, apply a field condition, sort and select visible columns.
   Owners can save the applied query for everyone. Reports sum visible numbers
   and optionally group counts and totals. Hidden columns are a display preference.

This first version uses logical tables in a shared schema, with field definitions,
validated JSON values and application-enforced links. Queries run in application
memory, intended for modest datasets. No arbitrary SQL, record deletion, field
type conversion, or freeform layout editor is exposed. Demo changes are temporary.

## Run locally

Use Python 3.13. In PowerShell from the repository root run

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
$env:ACCORD_DEV = "1"
.\.venv\Scripts\python manage.py migrate
.\.venv\Scripts\python manage.py adduser alex
.\.venv\Scripts\python manage.py adduser sam
.\.venv\Scripts\python manage.py runserver 127.0.0.1:8000
```

On Linux use `python3 -m venv .venv`, activate with `source .venv/bin/activate`,
run `export ACCORD_DEV=1`, then use `python` for the same pip and manage.py commands.

Visit http://127.0.0.1:8000/ as alex. Create a workspace, open Members and add
sam. Create a task assigned to sam. Sign in as sam in another browser profile,
filter by Assigned to me, add a comment and change its status. Refresh as alex
to verify the activity. Create another workspace to check separation.

Every account can create workspaces. The creator owns that workspace and
controls membership by existing username. Members can see all tasks in that
workspace, assign new work and comment. Only the assignee or owner can change
status. Removing a member transfers unfinished work to the owner. On
PostgreSQL, if assignment and removal overlap, the new task either joins
that handoff or the assignment is rejected.

Completed tasks retain the original assignee. If that person is no longer an active
workspace member when a task reopens, the owner takes over and the handoff
appears in task activity. Membership changes cannot revoke copies
already viewed or downloaded. Use separate workspaces for separate audiences.

## Database and checks

Development uses SQLite by default. For PostgreSQL set PGHOST, PGUSER, PGDATABASE,
PGPASSWORD and optionally PGPORT before migrating. Use an isolated development
database. The Django test runner requires permission to create a test database.

```sh
python -m unittest test_policy
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
python manage.py spectacular --validate --file schema.yml
```

The workflow in .github/workflows runs the integration suite on PostgreSQL.
All checks are also runnable locally without GitHub. HTMX is served locally
through django-htmx. The full-page forms work without JavaScript.

## API v1

Use a signed-in browser session with CSRF protection for writes or an API token.
For a local experiment run `python manage.py drf_create_token sam`. Keep the
token secret and send it in the Authorization header as `Token <value>`.
Tokens are long-lived and inherit all account permissions. Use a separate,
limited account for each experimental integration. Rotate with
`python manage.py drf_create_token -r sam`. Never send a token over plain HTTP
outside loopback. No AI model, API subscription or external identity service is required.

| Method | Path under /api/v1/ | Result or example JSON body |
| --- | --- | --- |
| GET | schema/ | OpenAPI JSON |
| GET | workspaces/ | Accessible workspaces with member IDs |
| GET | workspaces/{w}/people/ | Workspace directory and contact details |
| GET | workspaces/{w}/people/{user_id}/ | Workspace profile and linked record IDs |
| GET | workspaces/{w}/databases/ | Databases, sheets and field keys |
| GET, POST | workspaces/{w}/databases/tables/{s}/records/ | Paginated records or create with {"title":"Example","values":{"f3":"12.50"}} |
| GET, PUT | workspaces/{w}/databases/tables/{s}/records/{id}/ | Read or replace with title, values and current version |
| GET | workspaces/{w}/tasks/ | Workspace tasks |
| POST | workspaces/{w}/tasks/ | {"title":"Review quote","assignee":2,"due":"2027-01-15"} |
| GET | workspaces/{w}/tasks/{t}/ | Task details |
| POST | workspaces/{w}/tasks/{t}/status/ | {"status":"active"} |
| GET | workspaces/{w}/tasks/{t}/events/ | Activity in chronological order |
| POST | workspaces/{w}/tasks/{t}/events/ | {"body":"Review complete"} |

Use actual IDs and field keys returned by the API. Send linked IDs as integers
and other values as strings. A stale record version returns HTTP 409.
Use actual IDs from the workspace and task responses. Status values are
open, active and done. The browser and API call the same task services.
The activity feed is a collaboration feature, not an immutable audit log.

## Deployment direction

Keep ACCORD_DEV unset outside local experiments. Production settings require
SECRET_KEY, ACCORD_HOSTS (comma-separated), ACCORD_SOURCE_URL (matching source
archive), PostgreSQL variables above and a trusted PostgreSQL CA for verify-full.
Use a TLS-enabled WSGI deployment of accord.wsgi:application. Serve collected
static files locally. Never expose the development server. Run check --deploy.
Use a private database network, a separate migration account, restricted
runtime privileges, encrypted backups and recovery drills.

Before real organizational use, add authentication rate limiting, MFA, scoped
expiring credentials, an independent audit trail and deployment-specific
isolation tests. Keep untrusted files and agent execution out of the web process.
See ARCHITECTURE.md for the proposed virtualization boundary.

## Contributing and license

Use synthetic data. Include a regression test for each permission change,
run the checks above and submit a patch or pull request. Keep dependencies
open source and compatible with GNU AGPL v3. Document new services and their
offline operation. Contributions are accepted under AGPL-3.0-only.
See LICENSE. Preserve dependency notices and provide remote users with the
corresponding source of modified network versions under section 13.
