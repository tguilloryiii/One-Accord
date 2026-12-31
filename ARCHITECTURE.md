# One Accord architecture

## Implemented

Django templates with local HTMX search and a versioned REST API share
the same application services. Workspaces are the access boundary. User
accounts are installation-wide. Queries resolve membership before looking
up a task within its workspace. Permissions are checked on the server.
Task creation and status changes commit with their activity entries.

PostgreSQL is the target database. SQLite supports local experimentation.
The current application does not enforce database row policies or isolate
each tenant in a separate virtual machine. A compromised application process
could reach data available to its database role.

## Proposed infrastructure for sensitive deployments

1. Expose only a TLS gateway. Put the application in a private VM and keep
   the hypervisor management plane on a separate administrative network.
2. Run PostgreSQL on a dedicated machine or isolated VM. Allow database
   connections only from authorized application and maintenance hosts.
   Keep tested backup copies outside the primary failure domain.
3. For an optional disposable viewer, have an independent broker create a
   clean VM per job from a verified read-only image. Give it one authorized
   input, no database credentials, no host mounts and no general network.
   Accept only validated output. Destroy job storage on completion or timeout.
   Fail closed when isolation is unavailable. No document upload is enabled today.
4. For future assistants, use scoped identities and revocable grants through
   the API. Require a human decision for sensitive writes. Keep tools inside a
   separate sandbox and deny direct database and hypervisor access.

Before enabling the broker, test cross-workspace denials, job expiry, host
separation, cleanup after crashes and rejection of unexpected outputs.
The web application must never need an unrestricted hypervisor credential.
Keep virtual desktops, AI adapters and hypervisor choice optional.
