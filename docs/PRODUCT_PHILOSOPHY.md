# Legally On Track — Founder-First Product Philosophy

**Document type:** Product and UX principle  
**Applies to:** The entire Legally On Track application, including user
journeys, modules, workflows, notifications, forms, dashboards,
documentation, and AI-assisted features  
**Audience:** AI coding agents, product designers, developers, QA, and
anyone making product or UX decisions

------------------------------------------------------------------------

## 1. Core Product Principle

> **Don't make founders learn corporate compliance to use Legally On
> Track. Make Legally On Track understand corporate compliance so
> founders don't have to.**

Legally On Track should absorb as much of the complexity of company
compliance as possible and present users with clear, understandable
information and actions.

The product is not intended to make founders become company secretaries,
lawyers, accountants, or compliance specialists. It should help them
understand what matters, provide information when necessary, make
informed decisions, and complete the actions that genuinely require
their involvement.

**The system should carry the complexity; the user experience should
carry the clarity.**

This is a product-wide requirement, not merely a visual-design
preference.

## 2. Who We Are Designing For

The primary user may be:

- A first-time startup founder.
- A founder who has recently incorporated a company.
- A founder managing a small or growing private limited company.
- A director or business owner without a legal or compliance background.
- A company employee assigned administrative responsibilities.

Do not assume users understand the Companies Act, statutory filing
requirements, compliance applicability tests, financial thresholds,
company classifications, board or shareholder procedures, filing forms,
deadlines, or regulatory processes.

The interface should remain useful to experienced company administrators
and compliance professionals, but should not require specialist
knowledge for ordinary founder tasks.

## 3. The Product's Responsibility

Whenever possible, Legally On Track should:

1.  Collect relevant company information once and reuse it
    appropriately.
2.  Identify which information is missing.
3.  Determine which requirements may apply using approved application
    logic and maintained compliance rules.
4.  Translate technical requirements into plain-language explanations.
5.  Identify deadlines and actions that need attention.
6.  Generate or prepare documents using approved templates and available
    company information.
7.  Guide users through information collection and task completion.
8.  Track progress and communicate the current state.
9.  Explain when professional review or external action is needed.
10. Avoid asking users to repeat information already held by the system.

The product should do the administrative and computational work that can
safely be automated. It must not imply that automation has completed a
legal filing, professional review, approval, or other external action
unless that action has actually been completed and verified.

## 4. What the User Should Experience

At any point, a founder should be able to answer these questions without
understanding the underlying compliance framework:

-   **Where do things stand?** Is the company information complete? What
    is the overall status?
-   **What needs my attention?** Is there anything I need to provide,
    review, approve, sign, or complete?
-   **Why is it needed?** Why is the system asking for this information
    or action?
-   **What happens next?** What will Legally On Track do after I
    complete this step?
-   **Is someone handling it?** Is the task awaiting the founder, an
    internal administrator, a professional, or an external authority?

Prioritise these answers over technical explanations, internal process
details, and large collections of raw data.

## 5. Progressive Disclosure: Show Only What Is Needed

Do not expose every available field, setting, calculation, or technical
detail on the first screen.

Use progressive disclosure:

### Level 1 — Essential information

Show what is needed to understand the current situation and take the
next action: company profile summary, important compliance status,
upcoming or overdue actions, information the user must provide, and
documents requiring attention.

### Level 2 — Supporting details

Show additional context when the user opens a section or selects an
item: detailed company information, financial information by year,
director and shareholder records, obligation details, filing history,
and supporting documents.

### Level 3 — Advanced and technical details

Keep specialist information accessible to users who need it, but do not
force it into the default founder experience: applicability assessment
details, legal provisions and rule references, threshold calculations,
detailed compliance mappings, internal verification notes, and technical
audit trails.

Do not hide information that the user needs to make a meaningful
decision. Progressive disclosure means organising information
appropriately, not withholding important information.

## 6. Plain-Language Communication

Use language that a non-specialist can understand.

Prefer:

- "Add your financial information" over "Complete financial applicability inputs."
- "Due in 15 days" over unexplained statutory abbreviations.
- "We need this information to identify the requirements that apply to your company" over technical descriptions of threshold evaluation.
- "Waiting for your approval" over ambiguous workflow statuses.
- "Completed" only when the action is genuinely complete.

When a legal or technical term must be shown, retain the official term
where accuracy requires it, explain it in simple language, provide
contextual help where useful, and never replace legally significant
terminology with an inaccurate simplification.

Avoid unexplained abbreviations, internal team language, and generic
error messages.

## 7. Minimise User Effort and Repeated Data Entry

For every form and workflow, ask: **Can Legally On Track already know,
derive, retrieve, or reuse this information safely?**

-   Reuse existing company, director, shareholder, and financial records
    where appropriate.
-   Do not ask for the same information in multiple modules without a
    clear reason.
-   Prefill known information where safe and accurate.
-   Ask only for fields relevant to the user's current situation.
-   Separate required fields from optional fields.
-   Explain why a field is required.
-   Use sensible defaults only when valid and clearly communicated.
-   Allow users to review information before submission.
-   Preserve progress where the existing workflow supports it.
-   Validate entries clearly and close to the relevant field.

Never invent company information or silently infer legally significant
facts.

## 8. Action-Oriented UX

Every important status or notification should help the user understand
what to do.

Where relevant, communicate:

- What happened or what is needed.
- Why it matters.
- Who needs to act.
- When action is needed.
- What action is available.
- What happens after the action.

Use clear action labels such as Add information, Review details, Upload
document, Approve, Sign, View requirement, and Ask for professional
help.

Avoid vague actions such as "Proceed", "Manage", or "Process" when a
more descriptive label is possible.

Do not turn every informational item into an action. Distinguish between
information, recommendations, pending actions, and completed work.

## 9. Founder-Facing Experience and Internal Administration

Different users need different interfaces.

### Founder-facing experience

Prioritise company information, actions requiring founder involvement,
upcoming deadlines and important alerts, documents requiring input or
approval, progress and completion status, plain-language explanations,
and visibility into who is handling each task.

### Internal administration and professional workflows

Where appropriate, provide separate authorised interfaces for
applicability analysis and verification, legal and regulatory mapping,
threshold evaluation and exception handling, compliance rule
maintenance, obligation generation and review, internal notes and
quality checks, document review and preparation, client follow-up and
task assignment, and audit trails and operational monitoring.

**Do not expose internal administrative complexity to founders merely
because it exists in the backend.**

Equally, do not remove a founder's ability to understand a requirement,
review relevant information, provide consent or approval, or see the
status of work being performed on their behalf.

Enforce access restrictions through backend authorisation and tenant
isolation. Hiding a control in the frontend is not a security boundary.

## 10. Automation With Transparency and Human Oversight

Automation should reduce effort, not create false confidence.

-   Explain what the system is doing when the user needs to know.
-   Distinguish suggested, generated, reviewed, approved, submitted, and
    completed states.
-   Do not claim that a filing or external action has occurred without
    confirmation.
-   Identify information that needs user confirmation.
-   Escalate uncertain or exceptional cases for appropriate review.
-   Preserve relevant history and audit trails.
-   Provide a way to correct inaccurate company information.
-   Make important decisions traceable to the data and rules used.

AI-generated explanations, recommendations, and documents must not be
presented as verified legal conclusions unless they have undergone the
required review.

## 11. Enterprise UI Standards

Founder-friendly must not mean simplistic, childish, or visually
lightweight. The application should feel like a reliable enterprise SaaS
platform.

Use clear information hierarchy, consistent spacing and alignment,
restrained brand colours, professional typography, reusable design
components, readable tables where useful, clear status indicators,
accessible forms and controls, responsive layouts, and meaningful empty,
loading, success, warning, and error states.

Avoid dense technical dashboards as the default experience, excessive
cards and decorative elements, unnecessary fields and filters, oversized
headings and empty whitespace, long legal explanations on primary
screens, repeated data-entry forms, ambiguous status labels, and hiding
important information behind too many clicks.

Do not confuse enterprise design with displaying more information. A
professional interface presents the right information at the right time.

## 12. Requirements for Every New Module or Feature

Before designing or implementing a module, answer:

1.  Who is the primary user: founder, organisation administrator,
    professional, or platform administrator?
2.  What is the user's actual goal?
3.  What does the user need to know before acting?
4.  What can the system calculate, retrieve, prefill, generate, or
    manage?
5.  What information must the user genuinely provide?
6.  Can the workflow be shortened or divided into understandable steps?
7.  What should be visible by default?
8.  What should be available only under advanced details?
9.  What does the user need to understand about the result?
10. What happens next, and who is responsible?
11. Are permissions, tenant boundaries, and auditability preserved?
12. How will the experience work for a first-time founder with no
    compliance background?

Do not begin by copying the underlying legal or administrative process
directly into the UI. First understand the process, then design the
simplest accurate user experience around it.

## 13. Requirements for AI Coding Agents

Treat this document as a standing product requirement whenever
implementing a feature or UI change in Legally On Track.

AI coding agents must:

- Read and follow this document before designing or modifying user-facing workflows.
- Evaluate changes from a first-time founder's perspective.
- Prefer simpler workflows over exposing backend complexity.
- Reuse existing information instead of creating duplicate data-entry requirements.
- Preserve existing calculations, legal logic, APIs, permissions, and tenant isolation unless a change is explicitly requested and approved.
- Avoid redesigning unrelated modules when implementing a targeted change.
- Avoid introducing hardcoded assumptions about legal applicability.
- Identify when a proposed simplification could change legal meaning or hide an important decision.
- Explain unavoidable technical complexity in plain language.
- Include relevant role-based and regression tests.

If a requirement conflicts with this philosophy, flag the conflict and
propose a simpler alternative before implementation.

Do not silently remove functionality or legally significant information
in the name of simplification.

## 14. Definition of Done

A feature is not complete merely because it works technically. It should
also satisfy the following:

-   A first-time founder can understand its purpose.
-   The primary action is obvious.
-   The user is not asked for unnecessary information.
-   Technical terms are explained where needed.
-   The system handles the work it can safely automate.
-   Important statuses and next steps are clear.
-   Advanced details remain accessible to appropriate users.
-   Permissions and organisation data remain isolated.
-   Legal accuracy and auditability are preserved.
-   The interface is consistent with the wider product.

## 15. Final Decision-Making Rule

When choosing between two valid implementations, prefer the one that:

1.  Requires less specialist knowledge from the founder.
2.  Requires fewer unnecessary actions and less repeated data entry.
3.  Explains important requirements more clearly.
4.  Automates more administrative work safely.
5.  Preserves transparency, accuracy, user control, and auditability.
6.  Maintains a consistent enterprise experience.

The goal is not to hide corporate compliance from founders. The goal is
to make it understandable and manageable without requiring them to
become compliance experts.

------------------------------------------------------------------------

## Product principle to remember

> Legally On Track should work like a knowledgeable compliance partner
> in the background: understanding the company's situation, identifying
> what applies, organising the work, guiding the user when input is
> needed, and making the overall process feel simple and predictable.
