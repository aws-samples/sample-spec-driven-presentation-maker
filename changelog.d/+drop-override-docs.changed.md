- **Agents no longer add step-by-step builds on their own.** The guides told composers to use
  slide `override` (a slide that inherits another slide's elements) for progressive
  disclosure, highlights and agendas, so a request for an animated deck could turn ten slides
  into forty. `override` is gone from the guides and role documents: a slide is shown in steps
  only when the user asks, one slide per step, each written from a copy of the one before it.
  Decks that already use `override` still build. AWS stack: redeploy SdpmData and SdpmRuntime.
