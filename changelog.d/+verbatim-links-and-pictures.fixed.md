- **Links and pictures stay with what the import keeps verbatim.** A rotated, flipped or
  resized group and some WordArt keep their own XML. A link inside one pointed at a
  relationship the rebuilt slide does not have: the link was dead, and on the next import its
  text box was missing from the group's `elements`. The address is now saved with the XML and
  written back. A jump to another slide has no address, so it is dropped with a warning. A
  group with a gradient fill also keeps the pictures in it, which were missing after a
  rebuild. Local mode and the AWS stack (SdpmRuntime).
