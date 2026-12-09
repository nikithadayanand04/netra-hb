# UI redesign draft: where the new images go

Status: built (9 Dec 2026). The colours changed to a wine and blush palette with serif headings, after the user's reference screens. The welcome hero shows only the blood-tube image (no eye, palm or nail tiles). The two screen recordings are in app/static/video: blood_cells.mp4 (trimmed 3.5–11 s and cropped to remove the player button and the end card) plays behind the welcome hero, and vessels.mp4 (12 s) is the banner of About's Understand anaemia section. Both are muted, looping, decorative, and stop for reduced-motion users. Their source (a stock clip with a 'download from the link in the description' end card) still needs a licence check and credit.

## Look and feel

Taken from image 1 (gloved hand with the blood tube): a paper-collage style.

| Token | Value | Use |
|---|---|---|
| Paper | `#F6F4EF` warm off-white | page background |
| Ink | `#1C1F2A` | text, nav |
| Coral | `#E8664A` | accent, buttons, the "cut-out" border behind hero images |
| Refer red | `#A8323A` | "Refer for Hb test" (matches the "Anemic" labels) |
| Normal green | `#2F6B4F` | "Normal" (matches the "Normal" labels) |
| Halftone dots | 1.5 px ink dots, 10 px grid | thin texture behind hero images and section dividers |

- Fonts stay the same: Bricolage Grotesque for headings, Atkinson Hyperlegible for body. Both support Kannada and Hindi and are easy to read.
- Big, rounded image cards (20 px corners) with plenty of white space. Each page has one strong image instead of many small illustrations.
- Light mode first. Dark mode keeps the same layout with paper and ink swapped.

## Where each image goes

| # | Image | Where | How |
|---|---|---|---|
| 1 | Gloved hand holding a blood tube | **Front page (login / welcome)** hero, right half | Line next to it: "A blood test confirms anaemia. Netra-Hb helps decide who needs one." Coral cut-out edge and halftone dots behind it, like the original. |
| 2 | Blood vessel: normal vs anaemia | **About → "What is anaemia?"** (new short section at the top) | Side by side, with one caption: anaemia means fewer red blood cells carrying oxygen. Crop off the phone UI ("Visit site", arrows, "AI modified" chip). |
| 5 | Eyelid: pale vs pink | **Screen → Eyelid card** guide image; **Insights → "What the model looks at"** | On Screen it shows the pose (pull down the lower lid, photograph the inner rim). On Insights it shows the colour difference the model measures. |
| 3 | Nail: pale vs pink | **Screen → Nail card** guide image; Insights, same section | Same as above, for the nail bed. |
| 4 | Palm: pale vs normal | **Screen → Palm card** guide image; Insights, same section | Same as above, for the palm. |
| — | Screen recordings (2) | **Screen → "How to take the photo"** (short looping clip, muted) or **front page** demo | Need the files: save them to the Desktop and send again. |

Result screen: after a screening, show the matching guide image (3, 4 or 5) small next to the child's photo, so the health worker can compare "this photo" with "pale vs pink".

## Things to sort out before these go live

1. **Rights to use the images.**
   - Image 1 has a **rawpixel** watermark. It's a stock image: download the licensed copy from rawpixel (some are free with credit, some need a premium licence) instead of using a screenshot.
   - Image 2 carries **@themedicovibes** and an "AI modified" label, and it's a screenshot with phone controls on it. Ask the creator for permission and credit them, or I can draw a simple replacement illustration in the app's own style.
   - Images 3–5: where are they from? If they're AI-generated or from someone else's video, they need a source or credit line.
2. **Label them as illustrations.** Images 3–5 look like AI-generated or edited pictures, not patient photos. They are shown without a caption (user decision, 9 Dec 2026). They're used only to teach where and how to look. They must **never** go into training or testing data.
3. The sample patient photos on Screen stay the real dataset photos. Those are what the model was tested on.

## Pages after the redesign

1. **Welcome / sign in:** hero image 1, one-line purpose, two big buttons: "Screen a child" and "ASHA workspace (sign in)".
2. **Screen:** three big site cards (Eyelid, Nail, Palm) using images 5, 3 and 4. Each has a "what to photograph" caption and the daylight / no flash / no makeup chips. Sample patients sit below.
3. **Result:** a large refer / normal banner in refer red or normal green, the child's photo next to the matching guide image, then the details.
4. **Results / Insights:** the same data, restyled cards. Insights gets the "What the model looks at" strip of images 5, 3 and 4.
5. **About:** "What is anaemia?" with image 2 at the top, then the existing sections.
