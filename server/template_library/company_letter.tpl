@include _common_header.inc
@right {{document.date}}
{{inputs.addressee}}
@blank
### Subject: {{inputs.subject}}
{{inputs.body}}
@include _signature.inc
@include _footer_note.inc
