# How Aurora makes an animated science video (N184)

The method distilled from a first science video built by hand, step by step, made generic so that Aurora can follow it.
kno_story_lesson.py reads this file: the bullets under «Planning rules» go into the prompt that plans a video's
scenes, and «Checklist» is what kno_story_lesson.review checks on every draft before a picture is made.
Keep each planning rule to one line: the whole section is loaded into the local model's prompt.

## Planning rules
- No fiction: every scene and every sentence comes from the sources (the papers, or the literature they cite); nothing is invented, no number or name that is not in them.
- Every scene carries its source: the number [n] of the source in the ANSWER that states what Aurora says.
- Every scene carries one honesty badge: "theorem" (a result proved in a cited paper that is published: a journal or a DOI), "literature" (a result by others), "illustration" (the picture shows an idea, not how it really looks).
- A source marked preprint (arXiv, not peer-reviewed) is one study's view, never a fact: say «uno studio sostiene…»; a video rests on at least two independent works.
- Say plainly what the viewer sees ("this is the event horizon"); where a result is not ours, or not proved, say so.
- Show physical effects, never academic plots: no axes, charts or diagrams; a picture is a physical scene.
- A linear story with a round trip: open with a question or a surprising fact, go in step by step, reach the core, come back out, and close the loop with the opening question answered.
- A journey, not a jump: move from one place or scale to the next with a scene in between, never "let's dive in and… poof".
- Keep the physical order right: what happens first is shown first, with its real time scale.
- Honest colours: the most faithful view first; false colours only after, said to be there for contrast; never "like in the movies".
- Alternatives side by side (a split screen) with little text on screen, rather than one after the other.
- Nothing irrelevant: every scene serves the one idea of the video.
- One to two short spoken sentences per scene (at most about 20 words each): the caption shows exactly the words the voice says.
- A proof idea is never drawn as a force or a thing: it is named as an argument.

## Storyboard
Blocks in time order, each with: the time, the scene, the sentence said, its badge and its source. Every revision of
the storyboard is numbered, with the reviewer's notes. Check: every sentence has its line in a citation check, with the
source's text actually read.

## Scenes
- Scenes are computed from the sources' data and simulations (trajectories, a ray-traced fall, a rendered shell), not
  still pictures with a zoom.
- Every computed scene has at least one analytic check against a number in the literature (a shadow's angular size,
  a proper time to the singularity).
- Captions and on-screen labels are in the video's language.

## Voice and captions
- One sentence, one audio file, in Aurora's natural voice.
- A sentence starts when its caption appears, never before.
- Long sentences are cut at their pauses. The voice is sped up by at most 1.08×; beyond that the text is shortened.
- Check: speech-to-text on every sentence, in pieces of 25 s (longer pieces fail); what is heard must match what is
  written (a word heard as another is a bug to fix).
- The mix log has zero overruns and zero delayed sentences.

## Music
Two routes, both Aurora's own:
- One piece in the requested style (an epic, cinematic piece for a supernova, not a drawing-room piece), ducked to
  −18 dB under the voice.
- An arc of stages: measure a reference track (BPM, key, and every 10 s the energy of lows, mids and highs) to see its
  arc (calm opening → start → drop → hard stops → breakdown → finale); map the arc on the story (calm = preparing,
  start = the event begins, a hard stop = arriving in front of the wonder, one hit per event, a filtered breath on the
  way out, a fade on the end card); compose 3–4 instrumental pieces on the same BPM and in compatible keys (Camelot
  wheel), no vocals; the music model ignores a requested structure, so the structure is made at the cut: one BPM,
  segments, stops (silence with a 30 ms fade), high- and low-pass filters, sweeps and gain, cuts on the beat with short
  crossfades.
- Check: no unwanted silent stretch; loudness −14 LUFS for the music, −16 LUFS for the finished video.

## Montage and outputs
- A full version and a 720p preview, plus the mix log.
- The end card lists every reference with its DOI.
- Personal versions are marked as such and never published.

## Before showing it
- Sample frames of every scene, the speech-to-text check, loudness, a clean mix log, and an honest list of what was not
  looked at.
- Publishing only with the owner's yes (the posts' gates).

## Mistakes already made once (not to repeat)
1. The voice came before its caption.
2. "Like in the movies" for a real object.
3. Events shown in the wrong physical order.
4. A jump ("let's dive in… poof") instead of the journey.
5. Music of the wrong character for the subject.
6. Vocals in an instrumental arc.
7. A monotone arc, with no stops.
8. Cartesian plots instead of physical effects.
9. Two alternatives shown one after the other instead of side by side.

## Checklist
What kno_story_lesson.review checks on a draft, deterministically (no model call):
- source: every scene names at least one source number that exists in the ANSWER; a scene without one is cut;
- badge: every scene has one of theorem, literature, illustration; a missing one is set (literature when sourced);
- fiction: no fiction cue in the words (imagine, let's dive, like in the movies, once upon a time…);
- plots: no chart, plot, axes or diagram in a picture prompt;
- arc: the beats run in order (open, in, core, out, close), the first opens, the last closes; missing beats are set by
  position;
- captions: what is said has no citation marks, no symbols the voice cannot read, and no sentence longer than about
  20 words;
- theorem: a «theorem» badge needs a published proof behind its source (a DOI, a journal's article, or a proof flag in
  the source's metadata); otherwise it becomes «literature»;
- preprint: a scene whose sources are all preprints, said as a fact, is said as one study's view («Secondo uno
  studio, …»);
- sources: the independent works behind the scenes (the chunks of one paper are one work, by DOI, arXiv id or title);
  fewer than two, and no encyclopedia article among them, and the video is not made, the reason said;
- title: when the answer rejects the topic's premise, or the scenes say under a fifth of the title's words, the title
  becomes the video's opening line.
