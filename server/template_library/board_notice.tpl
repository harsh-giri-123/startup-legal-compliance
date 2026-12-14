@include _common_header.inc
# NOTICE OF MEETING OF THE BOARD OF DIRECTORS
Notice is hereby given that a meeting of the Board of Directors of {{company.legal_name}} will be held on {{meeting.date}}{{#if meeting.time}} at {{meeting.time}}{{/if}}{{#if meeting.end_time}} (to {{meeting.end_time}}){{/if}} at {{meeting.venue | default:"[venue]"}} to transact the business set out below.
### Agenda
{{#each meeting.agenda}}
{{@number}}. {{title}}
{{/each}}
{{#unless meeting.agenda}}
[Add agenda items in the meeting before sending]
{{/unless}}
{{#if meeting.is_virtual}}
### Participation through video conferencing
{{inputs.vc_details}}
> [Confirm the procedure for participation through video conferencing under Rule 3 of the Companies (Meetings of Board and its Powers) Rules, 2014 and SS-1, including any matters that may not be dealt with by video conference.]
{{/if}}
{{#if inputs.shorter_notice == "yes"}}
This meeting is being called at shorter notice to transact urgent business. [Confirm that the conditions in the proviso to s.173(3) are met.]
{{/if}}
@blank
Date of notice: {{inputs.notice_date}}
@include _signature.inc
@include _footer_note.inc
