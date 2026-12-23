---
description: "Read before writing a slide's notes, or when choosing how a PPTX deck delivers them — what the presenter is handed, settling the script before the elements, the register to write it in, where references go, and why a deck handed to the audience takes a separate Markdown notes file"
tags: [composer, translate, orchestrator]
---

# Speaker notes

A slide's `notes` is the presenter's script. The audience never reads it; one person does,
out loud, while the slide is on screen. Everything below follows from that.

Where the field lives and what the build does with it is the format's business:
`slide-json-spec` for slide JSON, `slide-html-spec` for HTML, and `deck-json-spec` for the
deck field that decides whether the notes travel inside the .pptx or beside it.

## Write what the presenter says, not what the slide holds

The common failure is notes that describe the slide instead of speaking to the audience. A
composer that has just decided what goes on the slide writes that decision down, and the
presenter is handed a specification they cannot read aloud.

```
❌ Meta-instruction: "Introduce the 6 main components of AgentCore.
   Runtime, Gateway, Memory, Identity, Observability, Built-in Tools.
   Emphasize that it's framework-agnostic and model-agnostic,
   working with existing tools and frameworks as-is."

✅ Presentation script: "Let's look inside AgentCore. There are six
   major components. I'll name them one by one, but don't worry about
   memorizing all of them. The key point is that none of these are
   tied to a specific framework or model. You can plug them right
   into the tools you're already using."
```

The test is whether a person could read the line out without rewriting it.

## The register

- Conversational language that can actually be spoken aloud. Written-only constructions —
  a long nested clause, a parenthetical aside, a bulleted fragment — do not survive being
  read out.
- Questions and calls to the audience belong here. They are what a script can do and a
  slide cannot.
- Say the thing the slide leaves implicit. The slide carries the claim; the notes carry why
  it is true, what it rules out, and what the presenter should expect to be asked.

A deck's own wording guide may narrow this further — `writing-ja` sets the register for
Japanese notes, for instance — and a guide of the user's own narrows it again.

## Writing them first, and where they are delivered

Settle the notes before the elements. The script is what tells you which facts the slide has to
carry and therefore what has to be drawn; starting from the drawing means deciding the shape of
an argument you have not written yet. Neither the order in the file nor the presence of `notes`
means anything to the build, so this is a way of working you may disagree with.

Where they are delivered is the deck's: `speakerNotes` in `deck.json` puts them inside the
.pptx or in a Markdown file beside it. Prefer the Markdown file for a deck the audience is
handed — an imported deck's notes are the previous presenter's, and they travel inside the file
unless they are taken out.

## References

When a slide's content rests on something published — official documentation, a blog post, a
paper — list the URLs at the end of the notes, after a `---` separator on its own line.

```
✅ With references: "...You can plug them right into the tools you're already using.
   ---
   https://docs.aws.amazon.com/bedrock/latest/userguide/agentcore.html"
```

The separator keeps the sources out of what is read out. The speaker view and the PPTX notes
show everything; an HTML deck's narration (`narration` in `deck.json`) reads and captions the
notes only up to that line (or an `<hr>`). In HTML notes, `<ruby>` gives a reading for a word
the voice gets wrong: the caption shows the base text and the voice reads the `<rt>`.

The separator does not hide anything. What follows it stays in the delivered file: an HTML
deck carries all of its notes, shown in its speaker view and readable in its source, and the
PPTX notes keep them too. Notes the audience must not see are deleted, not put after `---`.
