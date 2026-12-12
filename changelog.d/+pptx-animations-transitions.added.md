- **Object animations and slide transitions, opt-in per deck.** A slide JSON file can now
  carry `transition` (how that slide enters, including Morph by object / word / character)
  and `animations` (a main sequence plus one interactive sequence per trigger shape), and
  `deck.json` carries the two independent switches `animations.enabled` and
  `transitions.enabled`. Both default to off, an absent switch is off, and a deck written
  before this release builds byte-identically; `generate` / the CLI / both MCP servers also
  take independent `animation_mode` / `transition_mode` overrides (`inherit` / `on` / `off`)
  that never rewrite `deck.json`. Importing a PPTX derives each switch from what the file
  actually contained, recovers transitions, sequences, triggers, timing and `morphId` as
  editable JSON, and preserves anything it cannot decode semantically as raw XML in the
  import bundle with a hashed dependency manifest, so a GUI-edited deck round-trips instead
  of losing its motion. A shape inside a group is a target like any other: an `id` on a
  group's child names that shape, and the import puts the id of an animated group member
  on the child that rebuilds it. A group the import keeps as its own XML (rotated, a fill
  of its own, scaled vector art) is written back whole, so the ids of its members are
  recorded on the group instead, under `_groupMemberIds`, and an `id` on one of its
  children is reported as naming nothing. The authoring contract is three new optional
  guides —
  `read_guides(["animations"])` for object animations, `read_guides(["transitions"])` for
  slide transitions and Morph pairing, and `read_guides(["import-animations"])` for what an
  imported deck's motion becomes — loaded only when a switch is on or a slide already
  carries those fields, so ordinary still decks pay no context for any of them. Authoring
  coverage is deliberately partial and the guide says exactly where — the Animations
  ribbon's 35 entrance, 36 exit and 24 emphasis effects and 12 motion paths, media play, all
  53 transition effects and all three Morph variants are generated today, while sounds, a
  bookmark as a start trigger, media commands other than play and SmartArt builds are
  refused at generation by their catalog key rather than approximated. All of those but a
  SmartArt build are preserved when they arrive in an imported file. sdpm cannot place a
  SmartArt on a slide, so there is nothing for an animation on one to play on: the import
  leaves that animation out, goes on, and returns a `warnings` line naming the slide and the
  shape (the same for any shape the import does not carry over, and for a Morph name on
  one). Timing read as JSON loses only the effects on that shape, and an effect that played
  with one of them keeps its click; timing that could only be kept raw is left out whole for
  that slide. `warnings` is in the `import_attachment` result and in the bundle, so a reused
  bundle repeats it, and it is absent when nothing was left out. The hand-edit comparison
  (`diff_pptx`) lists the same lines under "Not compared". A shape the file keeps a picture
  for beside it (a 3D model, in `mc:Fallback`) comes over as that picture, and an animation
  on the shape comes over on the picture; one kept without a picture (an equation, ink) is
  a shape left out, with that warning for an animation on it. An interactive block is a
  target like any other element, on build and on import, and a `morphId` on one names both
  the block and the picture shown where it cannot run.
  `read_guides(["effect:flyIn"])` answers what a gallery
  animation actually does — measured from
  PowerPoint rather than guessed: a bare `effect:` returns the routing table (which effects
  move, resize, recolour, rotate, fade, wipe or follow a path), an effect name returns every
  behaviour it writes with keyframes and durations, and a transition name returns the
  `parameters` sets it accepts. A name the routing table shows qualified is asked for that
  way (`effect:entrance.bounce`, which is a different effect from `motionPath.bounce`). It
  rides on `read_guides` rather than being a tool of its own, and neither the tool's
  description nor its parameter's mentions the prefixes, because both are sent on every turn
  of every conversation including the decks that carry no animation. The guides that use them
  name them, and the `animations` listing entry points at `effect:`, so a role meets them
  where the work is; the MCP tool count is unchanged.
