#!/usr/bin/env bash
# Usage: userconf_switcher.sh [-d folder] [name|number]
# Lists every "user.conf*" file (user.conf.debug, ...) under the folder (recursive, default ~/userconfs
# or $USERCONF_DIR) and copies the chosen one to ~/qboo/mnt/fat/user.conf.
# Without an argument, opens a menu: arrows (or j/k) to move, Enter or Space to apply, q/Esc to quit.
set -euo pipefail

folder="${USERCONF_DIR:-$HOME/userconfs}"
target="$HOME/qboo/mnt/fat/user.conf"

if [[ "${1:-}" == "-d" ]]; then
  folder="${2:?-d needs a folder}"
  shift 2
fi
folder="${folder%/}"

if [[ ! -d "$folder" ]]; then
  echo "$folder: not a directory" >&2
  exit 1
fi

files=()
while IFS= read -r -d '' file; do
  files+=("$file")
done < <(find "$folder" -type f -name 'user.conf*' -print0 | sort -z)

if [[ ${#files[@]} -eq 0 ]]; then
  echo "$folder: no user.conf files" >&2
  exit 1
fi

names=()
for file in "${files[@]}"; do
  names+=("${file#"$folder"/}")
done

is_current() {
  [[ -f "$target" ]] && cmp -s "${files[$1]}" "$target"
}

apply() {
  mkdir -p "$(dirname "$target")"
  cp "${files[$1]}" "$target"
  echo "user.conf -> ${names[$1]}"
}

if [[ $# -gt 0 ]]; then
  for i in "${!names[@]}"; do
    if [[ "${names[$i]}" == "$1" || "$((i + 1))" == "$1" ]]; then
      apply "$i"
      exit 0
    fi
  done
  echo "Unknown entry: $1" >&2
  exit 1
fi

count=${#names[@]}
selected=0
current=()
for i in "${!files[@]}"; do
  if is_current "$i"; then
    current[i]=1
    selected=$i
  fi
done

tput civis 2>/dev/null || true
trap 'tput cnorm 2>/dev/null || true' EXIT

while true; do
  for i in "${!names[@]}"; do
    marker=" "
    [[ -n "${current[$i]:-}" ]] && marker="*"
    [[ $i -eq $selected ]] && printf '\e[7m'
    printf '%s %2d %s\e[0m\e[K\n' "$marker" $((i + 1)) "${names[$i]}"
  done

  IFS= read -rsn1 key
  if [[ "$key" == $'\e' ]]; then
    read -rsn2 -t 0.01 key || key=$'\e'
  fi
  case "$key" in
    '[A' | k) selected=$(((selected - 1 + count) % count)) ;;
    '[B' | j) selected=$(((selected + 1) % count)) ;;
    '' | ' ')
      apply "$selected"
      exit 0
      ;;
    q | $'\e') exit 0 ;;
  esac
  printf '\e[%dA' "$count"
done
