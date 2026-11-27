# Two-page rendering example

This excerpt from the March 31, 2026 Cheeky Pint interview with Christina Cacioppo demonstrates two distinct compositions at 600 × 760 points. Read the [publisher transcript](https://share.transistor.fm/s/08db68c5/transcript.txt) and [original episode](https://www.youtube.com/watch?v=lPtn-TVi97Q). The full approved edition is the separate aesthetic and editorial reference.

The Highway 101 illustration was generated for Pagecast. Its depiction of the sign is an editorial reconstruction. Original billboard language is attributed to Vanta in the interview. Libre Caslon Display and DM Sans are distributed under the included SIL Open Font Licenses.

## Input contract

Copy the manifest into a new edition directory. Supply the episode title, show, transcript source URL, fonts, and ordered pages. Each page has paper and ink hex colors, a list of blocks, and timestamped notes. Boxes use [left, top, width, height] in page points. Keep all content above the footer at y=730. Use image, heading, body, caption, and number blocks in a different arrangement when the material calls for it. Order blocks for a single-column mobile reading experience. An image needs a local path and alt text. Its optional focus coordinates are horizontal and vertical fractions in the range 0 to 1.

Run the renderer from the repository root. It writes a fixed-format PDF with selectable text, a responsive self-contained HTML reader and a JPEG contact sheet. Inspect the contact sheet and final artwork at reading size for collisions and accidental repetition. A block that cannot fit its text raises an error. The renderer does not evaluate whether a claim is true or a page makes a good editorial decision.
