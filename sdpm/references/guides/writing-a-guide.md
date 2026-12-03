---
description: "How to write a guide of your own: the frontmatter, the tags, how a guide of yours gets read, and what taking a bundled guide's name costs"
tags: [management, orchestrator]
---

# Writing a guide

A guide is one markdown file that decides one thing. Guides are one collection: the ones
shipped with sdpm and the ones you write sit in the same list, carry the same frontmatter
and are reached the same way, so your guide can shadow a shipped one by taking its name.

Put yours in `guides/` under your sdpm config directory, or point `SDPM_GUIDES_DIR` at a
directory of your own; on the hosted service, create it through the guides endpoint. Your
directory is searched first, so a guide you name `design-rules` replaces the shipped one for
you and for nobody else.

`list_guides()` returns two blocks: the user's own guides, then the bundled ones, each with
its description and its tags. `list_guides(role="composer")` narrows both to one role.

## Read the collection before you write

**Start by reading the guides that already cover your ground, in full.** Not the listing —
the guides. `list_guides(role=...)` gives you the names and one line each; that line is
written to help a caller decide whether to read, and it is too short to tell you whether the
thing you are about to write is already there.

Three things come out of reading them, and none of them comes out of the listing:

1. **Whether a guide already decides this.** If one does and you agree with it, there is
   nothing to write. If one does and you disagree, you are replacing it, not adding — and
   what replacing costs is set out below.
2. **Whether your subject is really one guide.** A rule about tables and a rule about
   headlines go to `table` and to the wording guide, not into one guide of your own.
3. **What not to repeat.** A guide that restates what another one says doubles the text a
   role carries, and the two drift. Say the thing once and let the other guide stand.

Read the format guide for your surface too (`slide-json-spec` or `slide-html-spec`). Half of
what looks like a missing rule is a field that already exists, and a guide cannot change what
the build does with a field.

## The frontmatter

Two keys, one per line, between two `---` lines:

```
---
description: "One line: what this guide decides, and when to read it"
tags: [composer, composer-pptx]
---
```

Both are required, and they are the only two. Nothing else is allowed —
a third key, a comment, an indented sub-key or a missing value makes the guide invalid, and
an invalid guide is reported in the listing instead of reaching a role. That is deliberate:
a guide that fails to parse would otherwise disappear silently from every role that needed
it. A single guide's text is capped at 24,000 bytes, because a guide has to arrive in one
`read_guides` result: past that budget the client files the result away and hands the model
only its ends, so a guide nobody can read in one call would be accepted and then lost.

## When one guide should become two

Split when the two halves are read at different moments, by different roles, or under
different conditions. A guide is loaded whole, so a reader who needs the second half pays
for the first.

- Two roles, one file: the orchestrator reads the first half and the composer the second.
  Split it; each half gets its own tag.
- One role, two conditions: half applies to every deck and half only to Japanese decks.
  Split it; the conditional half says so in its description.
- One role, one moment, two topics: leave it together. A reader who needs the tables also
  needs the charts beside them, and two files mean two reads and two chances to miss one.

The test is the reader, not the length. A 300-line guide read in one moment is one guide;
40 lines read in two unrelated moments are two.

If you came from a tool where a long document is split into an index and its parts, that
does not work here: a guide is read whole, so two files mean two reads rather than
a cheap first read. Length is a reason to **cut**, not to split. A guide over the cap is
carrying more than its reader needs — take out what the reader would not act on. If it
turns out the overflow is read at a different moment, the test above was already telling
you to split it, and the cap only made you notice.

## Which tags to set

Tags say who may be given this guide. The vocabulary is closed:

| Tag | The caller |
|---|---|
| `orchestrator` | planning a deck: brief, style, outline, dispatch |
| `composer` | building slides, in either mode |
| `composer-pptx` | building slides as slide JSON |
| `composer-html` | building slides as HTML |
| `style` | authoring or editing a style |
| `translate` | producing another language edition |
| `management` | working on sdpm itself, in no role |

Carry **every** tag the guide could be called under, not the one you had in mind. A guide
tagged only `composer-pptx` is invisible to an HTML composer, including in the listing — so
if it applies to both, tag `composer` and let both modes see it. Use the mode tags only for
something that genuinely does not exist in the other mode.

`management` is for a guide about sdpm itself rather than about a deck — this guide, and
`hand-edit-sync`. No role's tag set contains it, so it adds no reach on its own: carry it
*beside* the role tags of whoever has to act on the guide, and `management` then says what kind
of guide it is. A guide tagged `management` alone is found only by a caller listing guides with
no role at all.

## How a guide of yours gets read

A role is told what it must read in its own workflow document — the format specification and
the checks, named there because that document is the one layer a guide cannot replace. Nothing
in a guide's frontmatter can add to that list.

What makes your guide reach a role is its **`description`**. That line is what a role matches
your guide against when it decides whether this deck needs it, so write the condition into it:
"read before writing any slide text of a Japanese deck", not "Japanese writing rules". A
description that only names the subject leaves the role guessing whether it applies.

Your guides arrive in their own block, before the bundled ones, in every listing a role sees.
So a role never has to find yours among the whole bundled catalogue — but it does have to read the description
and decide, which is why the condition belongs there.

**Add a name of your own rather than taking a bundled one.** A guide of yours called
`design-rules` replaces the bundled `design-rules` for you: your text is what every role
receives from then on, and **every later change the project makes to that guide stops reaching
you.** Nothing reports it. That is the right trade only when you disagree with what the bundled
guide says and want it gone — which is a real case, and the only way to be rid of a rule you
reject. It is the wrong trade when you only wanted to add something, because then you have
frozen a document you did not want to own.

One thing does **not** freeze: the set of guides. It is recomputed from every guides
directory on every call — `$SDPM_GUIDES_DIR`, your config directory's `guides/`, then the
bundled ones — so a guide the project adds later still arrives, and what a role must read
still grows, whatever you have replaced.

**Four names are reserved** — `deck-json-spec`, `slide-html-spec`, `slide-json-spec` and
`verify`. A guide of yours taking one is reported invalid and the bundled body is what the
role reads. They are the exceptions your role document already names — read the precedence
paragraph there for what wins; this is only where the line is drawn in the collection.
Freezing one of these would not change a preference, it would make a later correction stop
arriving for the one document where arriving is the whole point. Everything else stays
replaceable, `storytelling-vocabulary` and the rest of the mandatory reading included.

## Naming a guide, and its one line

The file name is the guide's name, and it is what every caller types. It is a single name
with no dots, no slashes and no extension beyond `.md`: `storytelling-vocabulary`, `slide-json-spec`,
`acme-brand-rules`.

Name it after what it decides, not the category it belongs to. `chart-choice` says the thing it
settles; `charts` does not say what about charts, and `structure` does not say what is being
structured. If the name needs the description to make sense, rename it.

The description is one line and it is the only thing a caller sees before deciding to read
the guide. Write what the guide decides and when it applies. Two failure modes:

- Too broad to choose by: "Design guidance." Every guide is design guidance.
- A restatement of the name: "Rules for tables." The caller already read `table`.

Instead, name the decision: "Which table shape fits the data, and the row and column limits
beyond which a table should become a chart."

## Bringing in a document you already have

A house style, a review checklist, a wiki page, a skill you wrote for another agent: one
document, written for a human or for a different tool, that you now want sdpm to follow. It
almost never becomes one guide, because it was organised by subject and a guide is organised
by the moment it is read.

Read it once and mark each part with **who would read it and when**. Those marks are the
split, and they are the same test as further up: the orchestrator's parts and the composer's
parts separate; the parts that apply to every deck separate from the parts that apply only
under a condition. A document with four such marks is four guides, even if its author saw
one subject.

Then, for each piece:

1. Name it after what it decides, not after the section it came from.
2. Give it the tags of the roles that marked it — every tag it could be called under.
3. Write its description with the condition first, when it has one.
4. Register it, then read `list_guides` again. Doing them one at a time is what lets you see
   whether a piece landed where you meant it to.

Three things not to carry over:

- **Instructions about the other tool.** Commands, file layouts, the other agent's own rules.
  The reader here has sdpm's tools and nothing else.
- **Parts that restate what sdpm already does.** Read the guides the role's **Read first**
  line names before you write, and run `list_guides` for the rest. A paragraph that repeats
  the slide format costs the same as one that adds something, and contradicts it the moment
  the format changes.
- **The document's own preamble.** Its purpose, its history, who approved it. A guide opens
  with the decision it settles.

If a piece turns out to be two sentences, it is not a guide. Put those sentences in the
description of the guide they qualify, or in your deck's brief.

## Saying when to read it

The condition is checked by the reader, not by sdpm. No code looks at the deck's language,
the audience or the template and picks guides from it; selection is by tag alone. So the
description is where the condition goes, in words the caller can match against what it knows.

**When it applies to every deck you make, say so and give no condition.** "Read before
writing any slide text" is the whole first clause. The absence of a condition is the signal:
a caller that finds nothing to check reads it. There is no flag that forces this, by design
— what a role *cannot work without* is named in its workflow document, and that is the
project's statement, not yours.

Be clear about what that buys. A role decides from your description, so it can decide wrong.
Measured on one deck: a guide of the user's own whose description said to read it before any
slide text was read in the same `read_guides` call as the two guides the role document
declares, and `list_guides` was never called — the name came from the listing the entry
returned. That is the mechanism working, not a guarantee it fires every time.

**When it applies only sometimes, write the condition as the first clause.**

Worked through, for the Japanese-deck case. `writing-ja` holds how Japanese text is written
on a slide: line breaking, punctuation, the spacing between Japanese and Latin runs. Its
natural tags are `orchestrator` and `composer`, because the outline and the slides both carry
the text.

- Taking the name of a bundled guide to hold them would be wrong: this one adds, so nothing
  needs replacing, and replacing would freeze whatever it took the name of.
- A `language` condition in code is also wrong. Selection happens when the role starts,
  which is before the outline exists; a deck whose quotes are Japanese and whose body is
  English has no single answer; and one language is not a reason to add a selection axis that
  every future condition would then want.
- What works is the description: **"Read when the deck's language is Japanese — line
  breaking, punctuation and the spacing between Japanese and Latin text."** A composer that
  knows the deck's language reads the first clause and decides. A composer working in English
  skips it at no cost.

Write the condition the same way: a state the caller can observe about the deck, not a
preference about the guide.
