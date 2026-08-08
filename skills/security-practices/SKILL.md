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

For high-impact changes, state assumptions and request review by an appropriate security owner. Never claim a system is secure solely because a checklist passed.
