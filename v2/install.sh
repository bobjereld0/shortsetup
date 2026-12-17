#!/usr/bin/env bash
set -euo pipefail

repo="https://github.com/bobjereld0/shortsetup.git"
branch="v2"
base="${XDG_DATA_HOME:-$HOME/.local/share}/ShortsStudio"
source_dir="$base/source"
venv="$base/venv"

fail() {
  echo "$1" >&2
  exit 1
}

if command -v apt-get >/dev/null; then
  sudo apt-get update
  sudo apt-get install -y git ffmpeg python3 python3-venv xdg-utils fonts-liberation
  sudo apt-get install -y ttf-mscorefonts-installer </dev/tty || echo "Skipping Microsoft fonts. Captions will use a substitute font."
elif command -v dnf >/dev/null; then
  command -v ffmpeg >/dev/null || sudo dnf install -y ffmpeg-free
  sudo dnf install -y git python3 xdg-utils liberation-fonts
elif command -v pacman >/dev/null; then
  sudo pacman -S --needed --noconfirm git ffmpeg python xdg-utils ttf-liberation
elif command -v zypper >/dev/null; then
  sudo zypper install -y git ffmpeg python3 xdg-utils liberation-fonts
else
  echo "Unknown package manager. Install git, ffmpeg and Python 3.10 or newer yourself."
fi

command -v git >/dev/null || fail "git is missing"
command -v ffmpeg >/dev/null || fail "ffmpeg is missing"
encoders="$(ffmpeg -hide_banner -encoders 2>/dev/null)"
filters="$(ffmpeg -hide_banner -filters 2>/dev/null)"
[[ "$encoders" == *libx264* ]] || fail "Your ffmpeg has no libx264. On Fedora, enable RPM Fusion and install its ffmpeg."
[[ "$filters" == *" ass "* ]] || fail "Your ffmpeg has no caption support (libass)."
python3 -c 'import sys; sys.exit(not (3, 10) <= sys.version_info[:2] <= (3, 14))' || fail "Python 3.10 to 3.14 is required."

mkdir -p "$base"
if [ -d "$source_dir/.git" ]; then
  git -C "$source_dir" fetch --depth 1 origin "$branch"
  git -C "$source_dir" reset --hard FETCH_HEAD
else
  git clone --depth 1 --branch "$branch" "$repo" "$source_dir"
fi

[ -x "$venv/bin/python" ] || python3 -m venv "$venv"
"$venv/bin/python" -m pip install --upgrade pip
"$venv/bin/python" -m pip install --upgrade -r "$source_dir/v2/requirements.txt" deno

mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications"
launcher="$HOME/.local/bin/shorts-studio"
cat > "$launcher" <<LAUNCH
#!/usr/bin/env bash
export PATH="$venv/bin:\$PATH"
exec "$venv/bin/python" "$source_dir/v2/run.py"
LAUNCH
chmod +x "$launcher"

cat > "$HOME/.local/share/applications/shorts-studio.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Shorts Studio
Exec="$launcher"
Terminal=true
Categories=AudioVideo;
DESKTOP

echo "Setup done. Open Shorts Studio from your app menu, or run: $launcher"
