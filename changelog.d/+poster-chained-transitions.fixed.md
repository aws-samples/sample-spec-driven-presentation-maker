- **The picture of a block, and the HTML deck check's PNG, show the end of a transition
  that another transition started.** When a transition ending moved a value that a second
  transition follows (a registered custom property inside a `transform`, say), the build
  finished the first one and took the picture while the second was still under way, with no
  warning: a stack of layers that opens was pictured closed. The build now finishes what
  finishing starts, up to ten times. Local mode and the AWS stack (redeploy SdpmRuntime).
