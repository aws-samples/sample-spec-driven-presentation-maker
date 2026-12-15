- **A styled-text link can now be colored, bold or italic.** `{{#FF0000,link:URL:text}}`
  and `{{bold,#FF0000,14pt,link:URL:text}}` build one linked run with those styles, and
  `{{#FF0000:{{link:URL:text}}}}` is read the same way. Before, only a size could come
  before `link:`: with a color the link was dropped and the URL printed as text, and the
  nested form printed its tag. A tag that names `link` but cannot be read (link not last,
  a `}` in the URL) is now reported by lint as `broken-link-in-styled-text`. PPTX import
  keeps a link's own color, bold and italic; a link in the theme's link color stays plain.
  Local mode and the AWS stack (SdpmRuntime).
