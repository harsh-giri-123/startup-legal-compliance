@include _common_header.inc
# EXTRACT OF THE RESOLUTION OF THE BOARD OF DIRECTORS
## Meeting held on {{inputs.meeting_date}}
### Appointment of Statutory Auditor
{{#if inputs.consent_received == "yes"}}
The Board noted the written consent of the auditor and the certificate that the appointment satisfies the conditions in section 141 (Rule 4 of the Companies (Audit and Auditors) Rules, 2014).
{{else}}
> [Obtain the auditor's written consent and eligibility certificate before passing this resolution.]
{{/if}}
{{#if inputs.appointment_type == "first"}}
RESOLVED THAT pursuant to section 139(6) of the Companies Act, 2013 and the rules made thereunder, {{inputs.auditor_name}} (Firm Registration No. {{inputs.firm_registration_number}}){{#if inputs.auditor_address}}, {{inputs.auditor_address}}{{/if}} be and is hereby appointed as the first Statutory Auditor of the Company, to hold office until the conclusion of the first Annual General Meeting{{#if inputs.remuneration}}, at a remuneration of {{inputs.remuneration}}.{{else}}, at a remuneration to be fixed by the Board.{{/if}}
{{else}}
RESOLVED THAT subject to the approval of the members at the Annual General Meeting and pursuant to section 139(1) of the Companies Act, 2013 and the rules made thereunder, the Board recommends the appointment of {{inputs.auditor_name}} (Firm Registration No. {{inputs.firm_registration_number}}){{#if inputs.auditor_address}}, {{inputs.auditor_address}}{{/if}} as Statutory Auditor of the Company to hold office from the conclusion of that Annual General Meeting until the conclusion of the sixth Annual General Meeting thereafter{{#if inputs.remuneration}}, at a remuneration of {{inputs.remuneration}}.{{else}}, at a remuneration to be fixed by the members or as they may authorise.{{/if}}
{{/if}}
RESOLVED FURTHER THAT any Director of the Company be and is hereby authorised to intimate the auditor and to file the necessary forms with the Registrar of Companies and to do all acts necessary to give effect to this resolution.
@include _signature.inc
@include _footer_note.inc
