@include _common_header.inc
# EXTRACT OF THE RESOLUTION OF THE BOARD OF DIRECTORS
## Meeting held on {{inputs.meeting_date}}
### Resignation of {{director_change.director.full_name}}
RESOLVED THAT the Board takes note of the resignation of {{director_change.director.full_name}} (DIN: {{director_change.director.din | default:"[DIN]"}}) from the office of Director of the Company, tendered by letter dated {{director_change.submission_date | default:"[date]"}}, with effect from {{director_change.effective_date | default:"[date]"}}, pursuant to section 168(1) of the Companies Act, 2013.
{{#if director_change.reason}}
Reason stated in the letter: {{director_change.reason}}
{{/if}}
RESOLVED FURTHER THAT any Director of the Company be and is hereby authorised to file the necessary forms with the Registrar of Companies and to make the necessary entries in the statutory registers.
@include _signature.inc
@include _footer_note.inc
