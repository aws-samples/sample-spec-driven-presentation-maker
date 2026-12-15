- **A world land map in `data-libs`: `world`.** `data-libs="d3 world"` on an `htmlBlock`'s
  stage, or on an HTML deck's `<section>`, embeds the land of the world at 1:110m
  (world-atlas 2.0.2, from Natural Earth) with its decoder topojson-client 3.1.0, about
  62 KB, and the script reads it as GeoJSON in `world.land`, ready for a D3 projection. It
  holds no country borders. Until now a map needed its own data file wrapped in JS. The
  `interactive-figures` and `animated-figures` guides now say what a block can draw and how
  it can be operated, `slide-json-html-block` lists the CSS and the input PowerPoint for Mac
  passes to a block, and the new `slide-json-html-block-3d` guide covers figures built with
  CSS 3D transforms. Local mode and the AWS stack (redeploy SdpmData and SdpmRuntime).
