# Plan: Valor's poster-print avatar, three options (task 80da2a22)

**Stakes:** a wrong picture is thrown away and redone; nothing live changes and nothing merges but this plan.

## What is built
All output goes in `deliverables/` in the workspace, which git ignores, and is mirrored to the private Valor folder. The repo is public: company names, colours and logos never go in a commit.

1. **Reference.** The current hedcut master and its `gen_portraits.py` from the work vault set the face. Tom's attached poster print never arrived and isn't in the record, so the style comes from his written direction. The delivery says so.
2. **Masters, one per option, from Google's newest image model** (pick the newest Gemini image model the key lists; call the API directly with the hedcut as the reference image). The style is a flat-colour poster print: a few flat colours, the face built from flat planes, no skin texture, simple clear eyes, adult proportions, level relaxed brows, a closed level mouth. He wears a dark suit jacket with an open collar and no tie, in cream and warm greys. The company element is painted in one flat key colour so a script can swap it. The chest is left plain where the logo goes.
   - **A, vertical band** behind him, on a warm-grey field. A cream keyline runs along the band's edges, and a warm-grey rim separates his hair and jacket from the band.
   - **B, shirt** in the company colour, on a neutral field. The jacket is a mid charcoal so a black shirt still reads, and a dark shadow plane sits at the collar so yellow doesn't merge into the cream neck.
   - **C, full background field** in the company colour, with the figure cut out by a thin outline: cream on dark colours, charcoal on light ones. Colour reads strongest at 40 px this way. This is my third pick beside Tom's two.
   - Each master gets generated up to ~8 times and read by eye. I reject any that is photoreal, cartoony, villain-browed or grinning, or that has a circle on colour (it read as a flag before).
3. **`make_versions.py`** (Pillow, one config of company → colour and logo file). It replaces only the key-colour mask with the company colour, plus the outline colour in C. It places the logo mark, recoloured to cream, at a fixed chest box, and writes 1024 px and 40 px PNGs. The face pixels are the master's. It covers all five companies Tom listed.
4. **Logo marks** from each company's site or repo, reduced to a one-colour alpha mask.
5. **Contact sheet PDF, landscape.** Three options × the blue, yellow and black companies, each at full size, at a true 40 px, and at 40 px in a circle crop. It comes with one line per option on how it handles the black and yellow cases.

## Out of scope
Changing any live profile picture, sending anything, and code in this repo.

## Checks that show it works
- Outside the key mask and logo box, every company version is pixel-identical to its master (a numpy diff equal to 0). That proves the same face everywhere.
- At 40 px, the company colour must cover at least ~15% of the tile (A, C) or be visible in the shirt (B). The black version keeps the hair and jacket apart from the black, and the yellow version keeps the face apart from the yellow, both by ΔE against their neighbours and by eye.
- Every image gets read by eye at both sizes before it goes on the sheet. I name any that was a compromise.
- Edge cases: a logo with fine detail that vanishes at 40 px (keep it on the full size; say so), the light-stone company (same treatment as yellow), and key-colour antialiasing (recolour by hue distance with a soft mask, so no fringe is left).
