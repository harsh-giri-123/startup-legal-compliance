@include _common_header.inc
# CERTIFIED TRUE COPY OF THE {{#if resolution.is_special}}SPECIAL{{else}}ORDINARY{{/if}} RESOLUTION PASSED BY THE MEMBERS OF {{company.legal_name | upper}} AT THE {{resolution.meeting.type_label | default:"GENERAL MEETING" | upper}} HELD ON {{resolution.meeting.date | default:"[date]" | upper}}
### {{resolution.title}}
{{resolution.text}}
{{#if inputs.explanatory_statement}}
### Explanatory statement (s.102)
{{inputs.explanatory_statement}}
{{/if}}
Certified to be a true copy.
@include _signature.inc
@include _footer_note.inc
