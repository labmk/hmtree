# Security policy

## Reporting

Use GitHub's private **Report a vulnerability** form on the repository's **Security** tab. Do not
open a public issue for anything that lets someone read data they should not.

Only the newest release gets fixes. This is a small project run by volunteers; there is no bounty.

## What this project protects, and what it does not

hmtree holds the personal details of living people, so the threat model is
"another signed-in user" as much as "a stranger on the internet".

**In scope, and treated seriously:**

* Reading a person, tree, or media file you were not granted.
* Learning that a record *exists* without access — including through relation
  counts, search, error codes, or timing. Unauthorised records return **404,
  not 403**.
* Writing or deleting outside your permission (see `docs/architecture.md`, "Access").
* Getting in without HMC's token: a forged, expired or replayed `hm-access/1`
  token, or one for another app or audience.
* Acting as HMC's governor (`api/menu*`, `admin.backup`) without its token, or
  gaining anything from the `X-HM-Actor` header, which is for the log and is
  never authority.
* Escalating to admin.

**Known and accepted:**

* An administrator (HMC's `admin` level for hmtree) can read every tree. That
  is what the role is.
* A linked record is shared by design: everyone holding it sees edits. Linking
  is restricted to trees you already maintain for exactly this reason.
* Copies do not un-copy. Revoking access stops future reads; it cannot recall
  what was already taken.
* Media is served to any signed-in person who can read the person. There is no
  per-file permission.

## Deployment notes that are security-relevant

* **hmtree is reached through HMC and checks HMC's token on every route
  itself.** A WAN path can bypass the reverse proxy, so the app does not rely on
  anything in front of it. It verifies the token locally against
  `HMTREE_HMC_JWKS` and `HMTREE_HMC_AUD`, and refuses to start without them
  rather than run open.
* **Set `HMTREE_TRUSTED_PROXIES` correctly.** Behind a reverse proxy or tunnel,
  every request arrives from the proxy. If it is not listed, the per-address
  budget on `/api/client-error` and the `/metrics` address gate key on the
  proxy's address. If it is listed too broadly, a client can spoof the header
  and evade both.
* Run behind TLS, which HMC's origin provides.

## What has been tested

An authorised test of a live instance, all checks passing.
Covered: unauthenticated access to every API surface, non-admin access to
every administrative one, privilege escalation via `PATCH /api/me`, object
enumeration, path traversal on the backup/log/static/i18n download paths, SQL
injection through search, reflected XSS through the SPA fallback, response
headers, upload type enforcement, and information disclosure. The app's own
sign-in was in scope then and is not now: it is HMC's.

Two real findings came out of it and are fixed:

**`/metrics` was world-readable.** It reports family size and the number of
people who may use the app, and this app is published through a tunnel, so it was
readable from the internet. It now answers only callers whose address is not
globally routable — a Prometheus on the LAN — or a caller presenting
`HMTREE_METRICS_TOKEN` as a bearer token. Everyone else gets **404**, not 401:
an authentication prompt confirms there is something here worth returning for.

*Behind a reverse proxy or a tunnel, set `HMTREE_METRICS_TOKEN`.* The address
check depends on `HMTREE_TRUSTED_PROXIES` being right; if it is wrong, so is
this gate.

**No security response headers.** Now sent on every response:
`Content-Security-Policy` (with `frame-ancestors 'none'` and no inline
scripts), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
`Referrer-Policy: no-referrer`, `Permissions-Policy` denying camera,
microphone and geolocation, and HSTS *only* when the request arrived over TLS
— sending it on a plain-HTTP LAN deployment would lock an operator out of
their own instance.

The CSP names the configured basemap host in `img-src`/`connect-src`; changing
`HMTREE_MAP_STYLE` to another origin means the map goes blank until the policy
names it too.

### One that looked like a finding and was not

The metrics gate first used `ipaddress.is_private`, which reads as "not on the
internet" and is not: it is also true for the documentation ranges, so
`203.0.113.9` was admitted. The predicate is now `is_global`. Worth recording
because the original probe used a documentation address and the test passed
for the wrong reason.
