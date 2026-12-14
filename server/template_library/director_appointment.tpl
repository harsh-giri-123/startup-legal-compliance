@include _common_header.inc
# EXTRACT OF THE RESOLUTION OF THE BOARD OF DIRECTORS
## Meeting held on {{inputs.meeting_date}}
### Appointment of {{director_change.director.full_name}} as {{director_change.designation}}
{{#if inputs.appointment_basis == "additional"}}
RESOLVED THAT pursuant to section 161(1) of the Companies Act, 2013 and the Articles of Association of the Company, {{director_change.director.full_name}} (DIN: {{director_change.director.din | default:"[DIN]"}}) be and is hereby appointed as an Additional Director of the Company with effect from {{#if director_change.effective_date}}{{director_change.effective_date}}{{else}}{{inputs.meeting_date}}{{/if}}, to hold office up to the date of the next Annual General Meeting [confirm against s.161(1) and the Articles].
{{else}}
RESOLVED THAT subject to the approval of the members, and pursuant to section 152 of the Companies Act, 2013, the Board recommends the appointment of {{director_change.director.full_name}} (DIN: {{director_change.director.din | default:"[DIN]"}}) as {{director_change.designation}} of the Company.
{{/if}}
{{#if inputs.consent_received == "yes"}}
The Board noted the consent to act as director in Form DIR-2.
{{else}}
> [Obtain the consent in Form DIR-2 before the appointment.]
{{/if}}
{{#if inputs.dir8_received == "yes"}}
The Board noted the declaration in Form DIR-8 that the director is not disqualified.
{{else}}
> [Obtain the declaration in Form DIR-8.]
{{/if}}
RESOLVED FURTHER THAT any Director of the Company be and is hereby authorised to file the necessary forms with the Registrar of Companies and to make the necessary entries in the statutory registers.
@include _signature.inc
@include _footer_note.inc
