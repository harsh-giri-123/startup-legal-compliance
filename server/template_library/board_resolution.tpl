@include _common_header.inc
# CERTIFIED TRUE COPY OF THE RESOLUTION PASSED BY THE BOARD OF DIRECTORS OF {{company.legal_name | upper}} {{#if resolution.by_circulation}}BY CIRCULATION ON {{resolution.approval_date | default:"[date]" | upper}}{{else}}AT ITS MEETING HELD ON {{resolution.meeting.date | default:"[date]" | upper}} AT {{resolution.meeting.venue | default:"[venue]" | upper}}{{/if}}
{{#if resolution.number}}
## Resolution reference: {{resolution.number}}
{{/if}}
### {{resolution.title}}
{{resolution.text}}
Certified to be a true copy.
@include _signature.inc
@include _footer_note.inc
