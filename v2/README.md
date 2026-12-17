# Shorts Studio

Turns a long video into vertical shorts on your own PC.

## Install (Windows)

```powershell
irm "https://raw.githubusercontent.com/bobjereld0/shortsetup/v2/v2/install.ps1" | iex
```

Then double-click **Shorts Studio.bat** in Documents. Run the install command again to update.

## Steps

1. Paste a link or file path and choose how many clips.
2. Keep or skip each clip. Skipped clips are replaced.
3. Place the crop boxes: fill screen, two part, or full screen. Save the setup as a preset.
4. Adjust captions.
5. Export, edit the titles and descriptions, then publish or schedule to YouTube.

## What runs where

Transcription and video processing run locally. Transcript text is sent to Gemini to choose clips and write posts. Videos are sent to YouTube only when you press Publish.

Keys, sign-in tokens and projects are stored unencrypted in `%LOCALAPPDATA%\ShortsStudio\data`. Delete that folder on a shared computer.

Exports are saved in `Documents\Shorts`.
