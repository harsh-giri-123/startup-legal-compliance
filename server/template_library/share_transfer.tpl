@include _common_header.inc
# EXTRACT OF THE RESOLUTION OF THE BOARD OF DIRECTORS
## Meeting held on {{inputs.meeting_date}}
### Approval of share transfer
RESOLVED THAT pursuant to section 56 of the Companies Act, 2013 and the Articles of Association of the Company, the transfer of {{transaction.quantity}} {{transaction.share_class}} from {{transaction.transferor.name}} to {{#each transaction.transferees}}{{name}} ({{quantity}}){{#unless @last}}, {{/unless}}{{/each}}, under the instrument of transfer in Form SH-4 dated {{transaction.instrument_executed_on | default:"[date]"}}, received by the Company on {{transaction.instrument_received_on | default:"[date]"}}, be and is hereby approved, and the name of the transferee be entered in the register of members.
{{#unless inputs.stamp_duty_paid == "yes"}}
> [Confirm that the instrument of transfer is duly stamped before the transfer is registered.]
{{/unless}}
RESOLVED FURTHER THAT any Director of the Company be and is hereby authorised to endorse the share certificates or effect the transfer in dematerialised form as applicable and to update the register of members.
@include _signature.inc
@include _footer_note.inc
