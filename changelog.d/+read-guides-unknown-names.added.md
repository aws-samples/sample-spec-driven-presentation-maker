- **`read_guides` reports a name it cannot resolve instead of failing the call.** An unknown
  guide name comes back under `errors`, carrying the same list of what does exist that the
  exception carried, and the guides and catalog lookups that did resolve come back as usual.
  Before this, one typo returned nothing for the names that were right.
