# Writing rules

The editorial contract for this blog. These come from the planning page; keep them in sync if the plan changes.

## Shape

- 900–1,400 words, aiming for ~1,000–1,150. One module or one decision per post.
- English only.
- One narrative thread. No tables. Lead with a scene or an opinion.
- Sparse headings: two at most. Continuous narrative, not navigation.
- Plain-language background before specifics. Visible hedging.
- Close on a specific teaser about what is still broken, not a catchphrase.
- Humorous, light-hearted, first person. It has to sound like me, not like documentation.
- Lunch-break test: a mixed tech/non-tech reader should finish in one sitting, follow the
  story from prose plus one caption per figure, and never need a table or a stack of
  numbers to get the point.
- Number density: keep 3–5 anchor numbers per paragraph. Supporting counts, coordinates
  and method details go in footnotes or figure captions.
- Tics are rationed: at most a couple of `actually`, `quietly`, `still`, `honest` and
  `What…` openings per post.

## Figures

- At most three per post; a fourth needs to earn its place as a glanceable diagram.
- One idea per figure. The caption carries the claim; do not repeat an in-figure
  title/subtitle in the caption or the prose.
- Canvas 680–760 px wide; SVG labels at least 14 px, ticks at least 12.5 px, so they
  render at ~12 px or more in the ~747 px desktop content column.
- Keep to a handful of labels: if the figure needs a legend and three annotations to be
  understood, move it to a footnote or cut it.
- Every figure has alt text, and the SVG carries `<title>`/`<desc>` for accessibility.
- SVG budget ~50 KB; photos ~300 KB. No orphaned assets in `assets/img/`.

Format reference: <https://www.oliviali.me/freebiotics>.

Caution: self-deprecating works; flippant about a scientific error does not, especially where collaborators may read it. The humour carries the narration, not the mistakes.

## Every post has a type

The type decides the one required paragraph. If that paragraph is empty, the post is narration — not ready.

| Type | Required paragraph |
| --- | --- |
| `incident` | what I got wrong |
| `concept` | what changed between conditions that I didn't predict |
| `decision` | the rejected alternative and why it lost |
| `postmortem` | what dropped it |

## Gate

Don't write about a module until I have modified it successfully, or broken it deliberately and predicted the failure.

## Linking

- No commit SHAs in the prose.
- File links use GitHub permalinks: the commit lives in the URL, the link text stays plain ("the invariant module"), and links don't rot.
- Example: `[the invariant module](https://github.com/Gasta88/venomtriage/blob/<sha>/src/venomtriage/invariants/)`

## Front matter

```yaml
title: ""
date: YYYY-MM-DD
project: ""
type: incident | concept | decision | postmortem
tags: []
```

`project` and `type` exist so series and type indexes can be generated later without restructuring.

## Assets

- Draft figures live in `assets/drafts/` (git-ignored) and are linked as `/assets/drafts/...`.
- When publishing, move the post's figures to `assets/img/`, update the links to `/assets/img/...`, and commit post plus figures together.
- Never commit a figure that only a draft uses; the repo is public.

## Publishing and distribution

- Cadence: ~3 weeks, soft. Publish when a piece is ready and the learning landed.
- Scheduling: move approved pieces into `_posts/YYYY-MM-DD-slug.md` with figures in `assets/img/`; future-dated posts stay hidden until their date and are revealed by the daily GitHub Actions build. See `SCHEDULING.md`.
- Distribution: blog post plus a LinkedIn post. Never sent 1:1.
- Kill criterion: three posts published by end of March 2027, or stop and keep the portfolio static. If killed, publish the postmortem as post four.

## NDA vetting (before drafting)

- No data, results, or figures derived from protected work.
- No unpublished methods or analysis choices specific to a collaboration.
- No claims that identify or characterise collaborators' work.
- Written OK from the NDA counterparty — self-check alone is not enough.
  - Venomics collaboration items → Dr Maria
  - JustPlay items → employer
- Record the OK (date + who) on the planning page before publishing.
- No StnIG data or results anywhere.
