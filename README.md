# Pagecast

Give an editor or a capable multimodal agent one podcast or long-video link. The outcome is a relaxing illustrated edition with a fixed-page PDF, mobile reader, source notes and a contact sheet. The approved eight-page Vanta edition linked below is the floor. Every new episode has its own art direction.

## Start with a link

Ask the agent, “Make a Pagecast from [URL].” The agent follows .agents/skills/produce-pagecast/SKILL.md and stays with the edition through proofing. To collect sources directly:

    python start.py "EPISODE_OR_VIDEO_URL"
    python start.py "RSS_URL" --episode "EPISODE_GUID_OR_PAGE_URL"
    python intake.py "RSS_URL" --limit 3
    python start.py "EPISODE_URL" --transcript "captions.vtt"
    python start.py "EPISODE_URL" --media "recording.mp4" --transcribe

An RSS feed without a selection picks the most recent entry. A publisher page can advertise an RSS feed or accessible transcript/caption links. The optional video adapter tries publisher captions before automatic captions; it also accepts --video for other extractor-supported hosts. Local text, captions and recordings are accepted. Data is retained in work/intake with provenance and checksums. Review language, completeness, speakers and accuracy even when the intake status is ready.

Use a podcast RSS URL for channel batches. Feed intake deduplicates GUIDs within a run and reuses verified downloads. A repeated latest-N poll can miss backlogs longer than N; for a full backfill use a count covering the feed. A recurring poll, automatic editorial queue, deployment target and email delivery are separate integrations. This release creates neither a standing schedule nor a public site.

## Runtime and costs

Use Python 3.11+; create a virtual environment and run:

    python -m pip install -r requirements.txt

The RSS and local transcript paths use only the standard library. For YouTube or other supported video hosts install yt-dlp. To transcribe accessible audio yourself, install FFmpeg on the system and openai-whisper in the environment; model weights download on first use. Run --transcribe to opt into downloading/processing accessible media. Hardware, episode duration and model size determine turnaround. ASR does not establish speaker identity. Keep video frame times alongside transcript times when reviewing a screen recording or visual demonstration. Use python frame.py recording.mp4 00:12:30 work/frame.jpg to extract a reference still.

    python -m pip install yt-dlp
    python -m pip install openai-whisper
    python start.py "VIDEO_URL" --transcribe

The intake and render tools require no paid API key. Text editing and original illustration require a connected model host or a separately configured provider. Running these scripts alone does not call a writing or image model. A consumer subscription, an API worker and a self-hosted model have different costs. Use publisher transcripts first. If a host blocks access, request an authorized recording or transcript and retain the original URL. A transcript alone is insufficient when the argument depends on a demo, chart or gesture. For public release, use source imagery and excerpts you have permission to publish.

## Make and check the edition

1. Read AGENTS.md and the production skill. Compare the full transcript, time-coded inventory, and publisher description. Keep consequential claims and their qualifications visible in the main read.
2. Choose a composition for each page and compare a rough whole-issue thumbnail sheet with the Vanta reference before commissioning the art. Save visual prompts, source credits and revisions.
3. Supply an edition manifest and assets. examples/vanta/README.md documents blocks, page geometry, mobile order, notes and source links. The two-page example demonstrates two compositions; the full reference PDF and HTML document the accepted eight-page experience. The manuscript, art choice and editorial review are model/editor work.
4. Build the example and run offline regressions:

       python render.py examples/vanta/edition.json --out build/vanta
       python -m unittest discover -s tests -v

   Open edition.pdf, reader.html and contact-sheet.jpg. Verify actual phone, tablet, laptop and print as available. Review original source passages for metrics, quotes, speaker attribution and the ending. Judge readability with every note closed. Record an explicit quality verdict alongside the output.
5. Prepare a static site snapshot once approved. Replace the example URL with the intended site URL. Use a stable source URL and slug for revisions.

       python publish.py --approved --html build/vanta/reader.html --pdf build/vanta/edition.pdf --slug vanta --date 2026-03-31 --title "Christina Cacioppo on Vanta" --source "https://share.transistor.fm/s/08db68c5" --base-url "https://example.org/pagecast/" --out build/site

   The command prints the ready-to-host release directory. It contains an archive, stable edition links and feed.xml for RSS subscribers. Host that directory on your static site to release it. The command only writes local files.

## Source and quality references

- Approved eight-page benchmark. [PDF](https://chatgpt.com/library?file_id=libfile_519cae6650788191a231e0a9639dca06&account_id=personal) · [Interactive edition](https://chatgpt.com/library?file_id=libfile_3fcc004daf808191bb10dc81705dbb34&account_id=personal). Access depends on the owner’s sharing settings. The included two-page sample can run independently.
- reference/vanta-coverage.json: timestamp, subject, paraphrase and page placement; page zero identifies cuts.
- reference/editorial-standard.md: decisions evolved from reader feedback. Graduating from “mentioned in notes” to “visible with notes closed” was essential.
- Source episode: https://share.transistor.fm/s/08db68c5. Publisher transcript: https://share.transistor.fm/s/08db68c5/transcript.txt. The pilot used an existing local copy.
- Feed transcript specification: https://podcasting2.org/docs/podcast-namespace/tags/transcript
- Local transcription: https://github.com/openai/whisper
- Official YouTube caption download permissions: https://developers.google.com/youtube/v3/docs/captions/download

## Reproducibility and throughput

The repository includes a runnable two-page production example and a complete eight-page benchmark. To measure another worker against the floor, give it a new episode link and the repository only. Record minutes of source, transcript provenance, elapsed work time, image attempts, model usage when available, and revisions required. Compare its proof blind against the benchmark. Measure a supplied transcript, a public-captions run and audio-only separately. Passing deterministic tests verifies artifact handling; it does not establish how many high-quality episodes a subscription can produce or guarantee an editorial score.
## Use the link-to-draft runner

From a signed-in Codex CLI session, use a link and let the repository prepare the
job and hand the editorial work to Codex:

    python produce.py from-link "EPISODE_OR_VIDEO_URL" --codex

The editor model follows your Codex configuration unless you supply
`--editor-model`. The job stays local. If an image tool is unavailable, the
editor can save illustration briefs and leave the draft pending. Run the
command without `--codex` to prepare the same job for this chat or another
editor. For a supplied transcript, add `--transcript PATH`. For accessible media
that needs local transcription, add `--transcribe`, with `--media PATH` for a
local recording.

The job records provenance in source.json and protects the original transcript
with a checksum. When edition.json, coverage.json and review.md are ready,
run `python produce.py build JOB_DIRECTORY`. The build checks that each page
has a substantive claim in the main reading path and that each cut has a
reason. It outputs the PDF, interactive reader and contact sheet under draft/.
The proof sheet and review record still need an editor’s verdict.

## Watch a feed and publish to GitHub Pages

- To track a channel locally, run `python poll_feed.py "RSS_URL"` on each poll.
  It remembers episode IDs and prepares new sources under work/queue.
- For scheduled discovery on GitHub, set the repository variable
  `PAGECAST_FEED_URL` to a public podcast RSS feed. The workflow lists new episodes
  in its run summary and publishes a metadata-only artifact. It uses the Actions
  cache to remember seen IDs. If GitHub evicts the cache, previously seen items
  may reappear. It does not invoke an editor or transcription service.
- To deploy, set **Settings → Pages → Build and deployment → Source** to
  **GitHub Actions**. Put cleared, approved reader and PDF files under site/ and
  add them to site/editions.json. Each entry has slug, date, title, source,
  html, pdf and approved. The first four fields identify the episode. File
  paths are relative to the manifest directory. Set approved to true only
  after reviewing the final release. Run **Publish approved editions** on the
  default branch. The job builds the archive and RSS from the entire manifest,
  then deploys them together.
