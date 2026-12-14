@include _common_header.inc
# EXTRACT OF THE RESOLUTION OF THE BOARD OF DIRECTORS
## Meeting held on {{inputs.meeting_date}}
### Allotment of shares
RESOLVED THAT pursuant to {{#if transaction.issue_method == "private_placement"}}sections 42 and 62(1)(c) of the Companies Act, 2013 read with Rule 14 of the Companies (Prospectus and Allotment of Securities) Rules, 2014{{/if}}{{#if transaction.issue_method == "rights"}}section 62(1)(a) of the Companies Act, 2013{{/if}}{{#if transaction.issue_method == "esop"}}section 62(1)(b) of the Companies Act, 2013{{/if}}{{#if inputs.legal_basis}}{{inputs.legal_basis}}{{/if}}, and the Articles of Association of the Company, {{transaction.quantity}} {{transaction.share_class}} be and are hereby allotted to the persons listed below{{#if transaction.consideration_type == "cash"}} for cash{{/if}}{{#if transaction.consideration_type == "other_than_cash"}} for consideration other than cash{{/if}}{{#if transaction.consideration_type == "none"}} for no consideration{{/if}}:
@table Allottee | Number of shares | Class | Face value | Issue price
| {{#each transaction.recipients}} |
| {{name}} | {{quantity}} | {{transaction.share_class}} | {{transaction.face_value}} | {{transaction.issue_price | default:"[issue price]"}} |
| {{/each}} |
@end
RESOLVED FURTHER THAT any Director of the Company be and is hereby authorised to issue share certificates or credit the shares in dematerialised form as applicable, to make the necessary entries in the register of members and to file the return of allotment and other forms with the Registrar of Companies.
@include _signature.inc
@include _footer_note.inc
