# Instructions for AI coding agents — Legally On Track

These instructions apply to the whole repository and to every AI coding agent working on it (Claude Code, Cursor, Codex and others). `CLAUDE.md` imports this file, so keep project-wide agent instructions here rather than in a second copy.

> **Don't make founders learn corporate compliance to use Legally On Track. Make Legally On Track understand corporate compliance so founders don't have to.**

This is a long-term product requirement, not a temporary UI preference.

## 1. Mandatory reading: the product philosophy

**Before implementing any new feature, module, workflow, UI redesign, form, dashboard, or user-facing functionality, read and follow [docs/PRODUCT_PHILOSOPHY.md](docs/PRODUCT_PHILOSOPHY.md).**

This applies to:
- new feature development;
- improvements to existing features;
- UI/UX redesigns;
- bug fixes that affect user workflows;
- forms and onboarding;
- dashboards;
- AI feature integration;
- navigation and information-architecture changes.

The document is binding, not optional design guidance. Its §12 (questions for every new module), §13 (requirements for AI coding agents) and §14 (definition of done) apply to every such change.

## 2. Questions every implementation must answer

- Can the founder understand this without compliance expertise?
- Are we exposing unnecessary technical information?
- Can the application perform this work automatically?
- Are we asking the user for information we already have?
- Can the workflow be simplified?
- Is the next action presented clearly?
- Should this information be available only under advanced details?
- Does this belong in the founder interface or the internal administration interface?

## 3. Two complementary experiences

- **Founder-facing experience:** simple, guided, action-oriented and understandable without legal or compliance expertise.
- **Internal administration experience:** detailed, technical and operationally complete, so that authorised administrators and professionals can handle compliance complexity.

Do not expose internal operational complexity to founders unnecessarily. Do preserve transparency, legally significant information, approvals, user control and auditability. Hiding something in the frontend is not access control: permissions and tenant isolation are enforced by the backend.

## 4. Simplify the experience, not the system

The philosophy does not authorise unnecessary changes to:
- business logic;
- legal applicability calculations;
- compliance rules;
- database structures;
- APIs;
- authentication;
- role permissions;
- multi-tenant isolation;
- existing workflows.

Simplify the experience without compromising legal accuracy or system functionality. If a proposed simplification needs a business-logic change, identify the change and explain its implications **before** implementing it. Never silently remove functionality or legally significant information in the name of simplification.

## 5. When asked for a UI improvement

1. Evaluate the current interface from a first-time founder's perspective.
2. Identify unnecessary complexity.
3. Recommend a simpler information hierarchy.
4. Separate essential information from advanced information (progressive disclosure, philosophy §5).
5. Prefer automation and guided workflows over manual data entry.
6. Keep enterprise-grade visual quality (philosophy §11; existing tokens and conventions in [docs/ui/01_ui_consistency_report.md](docs/ui/01_ui_consistency_report.md)).
7. Preserve existing functionality unless explicitly told otherwise.

Do not redesign unrelated pages or modules as part of a targeted change.

If a request conflicts with the philosophy, flag the conflict and propose a simpler alternative before implementing.
