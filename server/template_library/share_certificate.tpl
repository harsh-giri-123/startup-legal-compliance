@include _common_header.inc
# SHARE CERTIFICATE
## Certificate No. {{inputs.certificate_number}} · Folio No. {{inputs.folio_number}}
@table Particular | Detail
| Name of shareholder | {{inputs.holder.name}} |
| Class of shares | {{transaction.share_class}} |
| Number of shares | {{inputs.holder.quantity}} |
| Distinctive numbers | {{inputs.distinctive_from}} to {{inputs.distinctive_to}} |
| Face value per share | {{transaction.face_value}} |
| Amount paid up per share | {{inputs.paid_up_per_share}} |
| Date of {{#if transaction.type == "allotment"}}allotment{{else}}{{#if transaction.type == "transfer"}}transfer{{else}}entry{{/if}}{{/if}} | {{#if transaction.effective_date}}{{transaction.effective_date}}{{else}}{{transaction.date}}{{/if}} |
@end
This is to certify that the person named above is the registered holder of the shares described above, subject to the Memorandum and Articles of Association of {{company.legal_name}}.
> [Given under the common seal, if any, of the company. Confirm the signatories required by Rule 5(3) of the Companies (Share Capital and Debentures) Rules, 2014.]
@sig
{{signatory.full_name}} || {{inputs.signatory_2}}
Director || Director / Company Secretary
@end
@include _footer_note.inc
