---
name: security-practices
description: Apply or review secure engineering practices for authentication, authorization, secrets, sensitive data, input validation, injection prevention, logging, cryptography, dependency risk, and trust boundaries. Use for endpoints, identity, permissions, tokens, uploads, webhooks, credentials, personal data, or security-sensitive configuration.
---

# Security Practices

Protect the asset at the boundary where trust changes, and fail closed when evidence is missing.

## Workflow

1. Identify assets, actors, entry points, trust boundaries, and plausible abuse cases.
2. Verify identity, then authorize the exact action on the exact resource.
3. Validate structure, size, type, range, and ownership before processing input.
4. Use parameterized APIs and context-appropriate output encoding.
5. Minimize privileges, credential scope, retained data, and exposed metadata.
6. Add auditable security events without recording secrets or sensitive payloads.
7. Test unauthorized, cross-tenant, replay, malformed, oversized, and expired-credential scenarios.

## Guardrails

- Keep secrets out of source, command lines, logs, exceptions, analytics, and generated artifacts.
- Use maintained cryptographic libraries and established protocols; do not invent cryptography.
- Compare security-sensitive values with constant-time helpers when relevant.
- Protect state-changing browser requests against cross-site request forgery and unsafe cross-origin access.
- Set explicit timeouts and limits for external calls, parsing, decompression, and uploads.
- Verify webhook signatures over the original bytes and enforce replay limits.
- Redact sensitive values at their model or serialization boundary.
- Pin and review dependencies proportionally to supply-chain risk.

## Authorization-first handlers

Check permission before any business logic runs — not interleaved with it, and never after a side effect has already happened:

```python
async def update_billing_profile_resolver(data: UpdateBillingProfileInput, info: Info) -> UpdateBillingProfileResult:
    authorization_manager = get_authorization_manager(info)

    try:
        await authorization_manager.authorize_billing_profile_update(profile_id=data.profile_id)
    except Forbidden as error:
        logger.info("Authorization denied", error=str(error))
        return UpdateBillingProfileResult(ok=False, error_message=error.error_code)

    # only reachable once authorized
    service = get_billing_service(info)
    ...
```

Authorize the specific resource, not just the action class — "can this user update billing profiles" is a different, weaker check than "can this user update *this* billing profile":

```python
class AuthorizationManager:
    async def authorize_billing_profile_update(self, profile_id: str) -> None:
        has_access = await self._check_resource_access(
            user_id=self.current_user.user_id,
            resource_id=profile_id,
            permission="update",
        )
        if not has_access:
            raise Forbidden(f"No update access to billing profile {profile_id}")
```

This is also the IDOR and mass-assignment check: never trust a resource id or an owner id supplied by the caller without verifying the authenticated identity actually owns or is granted access to that resource, and never bind a request body directly onto a domain model — map only the fields the operation is allowed to set, so a caller can't smuggle in `is_admin: true` or someone else's `owner_id` through an unvalidated field.

## Input validation and sanitization

Validate at the boundary, before domain code ever sees the value:

```python
async def create_order_resolver(data: CreateOrderInput, info: Info) -> CreateOrderResult:
    if not is_valid_email(data.contact_email):
        return CreateOrderResult(ok=False, error_message="INVALID_EMAIL_FORMAT")
    if len(data.notes or "") > 1000:
        return CreateOrderResult(ok=False, error_message="NOTES_TOO_LONG")
    if data.quantity <= 0:
        return CreateOrderResult(ok=False, error_message="INVALID_QUANTITY")
    # now safe to pass to domain
```

Sanitize anything that will be rendered, stored as a filename, or used to build a search pattern:

```python
import bleach
import re

def sanitize_html(content: str) -> str:
    return bleach.clean(content, tags=["p", "br", "b", "i", "u", "ul", "ol", "li"], attributes={}, strip=True)

def sanitize_filename(filename: str) -> str:
    filename = os.path.basename(filename)  # strip path components
    return re.sub(r"[^\w\-_.]", "_", filename)
```

## Injection prevention

Always use parameterized queries — never interpolate user input into a query string:

```python
# GOOD
async def get_order_by_reference(self, reference: str) -> Order | None:
    row = await self.db.fetchone("SELECT * FROM orders WHERE reference = $1", reference)
    return Order.from_row(row) if row else None

# BAD — injection vulnerable
async def get_order_by_reference(self, reference: str) -> Order | None:
    row = await self.db.fetchone(f"SELECT * FROM orders WHERE reference = '{reference}'")
```

Document-store queries are generally injection-safe by construction, but a caller-supplied field name used to build a sort or filter clause is not — validate it against an explicit allow-list:

```python
ALLOWED_SORT_FIELDS = {"created_at", "updated_at", "status"}

async def list_orders(self, sort_by: str = "created_at") -> list[Order]:
    if sort_by not in ALLOWED_SORT_FIELDS:
        raise ValueError(f"Invalid sort field: {sort_by}")
```

## Secrets management

Never hardcode a secret; load it from the environment or a secret manager, and fail fast if it's missing:

```python
import os

SERVICE_CREDENTIAL = os.environ.get("SERVICE_CREDENTIAL")
if not SERVICE_CREDENTIAL:
    raise ValueError("SERVICE_CREDENTIAL environment variable required")
```

Never pass a secret as a CLI flag — command-line arguments are visible to every process on the host via `ps aux` and `/proc/<pid>/cmdline`. Use the tool's environment-variable equivalent instead:

```bash
# WRONG — leaks the token to any co-tenant process
some-cli check --registry.accessToken "${API_TOKEN}" schema.graphql

# RIGHT — read from environment
set -a; . .env; set +a
some-cli check schema.graphql
```

Never log a secret, even at debug level — a header dump or a raw request body is often enough to leak an auth token.

## Redacting sensitive fields in structured logging

A structured-logging decorator that auto-serializes function arguments is convenient but dangerous by default: its built-in redaction is usually a short, fixed keyword list (`api_key`, `token`, `password`) and will not catch every field name your codebase actually uses (`subject`, `content`, `user_ids`, a nested value object). Don't rely on a deny-list of field names at every call site — it silently stops protecting the moment someone adds a new sensitive parameter and forgets to update the list.

**Redact at the model, not the call site.** Override the string representation of any dataclass or value object that carries credentials or PII, so every caller gets the redaction automatically:

```python
def hide_sensitive_fields(instance, secret_fields: list[str]) -> str:
    values = {f: ("<redacted>" if f in secret_fields else getattr(instance, f)) for f in instance.__dataclass_fields__}
    return f"{type(instance).__name__}({values})"

@dataclass(frozen=True)
class BasicAuth:
    username: str
    password: str

    def __repr__(self) -> str:
        return hide_sensitive_fields(self, secret_fields=["username", "password"])
```

Pass value objects through service and port signatures instead of loose primitives — a function that takes `username, password` as two separate strings can't protect itself; a function that takes one `BasicAuth` value object protects every caller at once.

**Always exclude request-context objects from structured logs.** A framework request/context object (a GraphQL resolver's `info`, an HTTP request object) is often itself logged by convenience, and its default representation frequently exposes the raw, unparsed request body — including fields the domain input type would have redacted — plus session or auth tokens. Explicitly exclude these objects from the logging decorator's arguments rather than assuming the framework redacts them:

```python
@log(ignore=["info"])
async def my_resolver(data: MyInput, info: Info) -> MyResult:
    ...
```

If the input argument (`data` above) is a dataclass with its own redacting `__repr__`, don't also add it to the ignore list — the model-level redaction already protects it, and the log retains the structured field names (useful for debugging) instead of losing the whole payload.

**Audit reflex when reviewing code:** any logging decorator on a function that takes a framework request/context object is suspect until you confirm that object is excluded. Any logged function with a credential-shaped primitive parameter (`username`, `password`, `token`, `subject`, `phone`) should either be refactored to a redacting value object or have every sensitive argument explicitly excluded. After fixing a leak, remember that past log entries persist for the platform's retention window — audit the blast radius and rotate any credential that was actually exposed.

## File upload security

```python
ALLOWED_EXTENSIONS = {".pdf", ".doc", ".docx", ".txt"}
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB

async def upload_file(file: UploadFile, owner_id: str) -> UploadResult:
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise InvalidFileError(f"File type not allowed: {ext}")

    content = await file.read()
    if len(content) > MAX_FILE_SIZE:
        raise InvalidFileError("File too large")

    safe_filename = sanitize_filename(file.filename)
    storage_path = f"uploads/{owner_id}/{uuid.uuid4()}/{safe_filename}"

    detected_type = magic.from_buffer(content, mime=True)
    if not is_allowed_mime_type(detected_type, ext):
        raise InvalidFileError("File content doesn't match extension")

    await storage.upload(storage_path, content)
    return UploadResult(path=storage_path)
```

## Log injection

Standard logging does not escape `\n`/`\r` in formatted arguments — an attacker-controlled value like `email="foo\nFAKE LOG LINE"` forges a second log line. This matters most for values pulled from unverified tokens (a JWT header decoded before its signature is checked):

```python
def _sanitize(value: str | None) -> str | None:
    if value is None:
        return None
    return str(value).replace("\n", "\\n").replace("\r", "\\r")

logger.error(
    "Token validation failed: %s [email=%s aud=%s]",
    error,
    _sanitize(unverified.get("email")),
    _sanitize(unverified.get("aud")),
)
```

## Least-privilege IAM

Grant the deploy or runtime account the narrowest role that matches what it actually does. A blanket data-owner role that grants full read/write/delete on every collection is convenient but wildly over-scoped for an account that, say, only manages indexes — prefer the scoped equivalent (an index-management role, a read-only role, a per-resource role) and document any exception explicitly (e.g. a migration job that genuinely needs write access at deploy time).

## Inject external URLs, don't bake them in

A hardcoded external service URL used for audience or signature validation silently breaks on a rename or migration. Drive it from configuration:

```python
EXTERNAL_SERVICE_URL = os.environ.get("EXTERNAL_SERVICE_URL", "http://localhost:8080")
ACCEPTED_AUDIENCES = {EXTERNAL_SERVICE_URL, GATEWAY_URL}
```

## Rate limiting

```python
class RateLimiter:
    def __init__(self, max_requests: int, window_seconds: int):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.requests: dict[str, list[datetime]] = defaultdict(list)

    def is_allowed(self, identifier: str) -> bool:
        now = datetime.now(tz=timezone.utc)
        window_start = now - timedelta(seconds=self.window_seconds)
        self.requests[identifier] = [t for t in self.requests[identifier] if t > window_start]
        if len(self.requests[identifier]) >= self.max_requests:
            return False
        self.requests[identifier].append(now)
        return True
```

## Key conventions

1. Authorization first — check permissions before any business logic, and on the exact resource, not the action class.
2. Validate all external input at the API boundary.
3. Parameterized queries always; never interpolate user input.
4. No hardcoded secrets — environment variables or a secret manager, including for external service URLs.
5. Sanitize user input before display, storage, or logging.
6. Validate uploaded files by extension, size, and actual content type.
7. Rate-limit sensitive or expensive operations.
8. Log security-relevant actions, but never secrets or full request bodies.
9. Least-privilege IAM for every deploy and runtime account.
10. No secrets in CLI flags — they're visible to every process on the host.
11. No finding without a concrete attack input and a concrete reachable path — "could be risky" alone isn't a finding.
12. Rank severity by what an attacker can actually reach in this deployment, not by distance from an idealized checklist.
