- **No HTML deck URL lives longer than 15 minutes.** The 4-hour presigned Present URL is
  gone, and with it the accepted risk that anyone holding the link could open the deck until
  it expired, even after the deck was made private. Present fetches the 15-minute in-app URL
  after sign-in, and the deck page's frame-src applies to it. AWS stack (redeploy SdpmWebUi).
