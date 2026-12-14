@include _common_header.inc
# AGENDA – {{meeting.title | upper}}
## {{meeting.date}}{{#if meeting.time}} at {{meeting.time}}{{/if}} · {{meeting.venue | default:"[venue]"}}
{{#each meeting.agenda}}
{{@number}}. {{title}}
{{/each}}
{{#unless meeting.agenda}}
[No agenda items yet]
{{/unless}}
{{#if meeting.has_agenda_notes}}
### Notes on agenda
{{/if}}
{{#each meeting.agenda}}
{{#if description}}
### Item {{@number}}: {{title}}
{{description}}
{{/if}}
{{/each}}
@include _footer_note.inc
