- **A slower start-up fetch no longer replaces a user's newer template list with an older
  one.** The agent keeps each user's template and guide lists from `start_presentation` for
  the life of its process. When two fetches for one user ran at once, the one that finished
  last was kept, even when it had read the lists first (before an upload). Now each fetch
  takes a generation when it starts, and a fetch that started before a newer stored one, or
  before the cache was cleared, is dropped. AWS stack: redeploy SdpmAgent.
