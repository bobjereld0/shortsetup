# Shorts Studio

Turns a long video into vertical shorts on your own PC.

## Install (Windows)

```powershell
irm "https://raw.githubusercontent.com/bobjereld0/shortsetup/v2/v2/install.ps1" | iex
```

Then double-click **Shorts Studio** (the `.vbs` file) in Documents. It opens without a black window. The **Terminal** button in the app shows what the console would have printed, and its **Quit app** button closes the program. When the repository changes, an **Update available** button appears in the app.

## Install (Linux)

```bash
curl -fsSL https://raw.githubusercontent.com/bobjereld0/shortsetup/v2/v2/install.sh | bash
```

## Install (Linux)

```bash
curl -fsSL https://raw.githubusercontent.com/bobjereld0/shortsetup/v2/v2/install.sh | bash
```

## Steps

1. Paste a link or file path and choose how many clips.
2. Keep or skip each clip. Skipped clips are replaced.
3. Trim clips and place the crop boxes: fill screen, two part, or full screen. Save the setup as a preset.
4. Adjust captions.
5. Pauses are cut automatically. Choose sound effects, or keep a pause.
6. Export all, check the thumbnails, titles and descriptions, then publish or schedule to YouTube.

## What runs where

Transcription and video processing run locally. Transcript text is sent to Gemini to choose clips and write posts. Videos are sent to YouTube only when you press Publish.

Keys, sign-in tokens and projects are stored unencrypted in `%LOCALAPPDATA%\ShortsStudio\data`. Delete that folder on a shared computer.

Exports are saved in `Documents\Shorts`. On Linux, data is in `~/.local/share/ShortsStudio/data` and exports are in `~/Documents/Shorts`.

Use **Storage** in the app to move files to Trash or delete them. On Linux, data is in `~/.local/share/ShortsStudio/data` and exports are in `~/Documents/Shorts`.

Use **Storage** in the app to move files to Trash or delete them.

Sound effects come from [SFX Kit](https://github.com/wyzowl/sfx-kit) (CC0), downloaded on first use.
