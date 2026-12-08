#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# Script de reconstruction de /goinfre/$USER lors d'un changement de machine
# Usage : ./setup_goinfre.sh [--all | --dirs | --clones | --tools]
# ==============================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

GOINFRE_DIR="/goinfre/${USER}"
REPOS_DIR="${GOINFRE_DIR}/repos"
TOOLS_DIR="${GOINFRE_DIR}/tools"
BIN_DIR="${GOINFRE_DIR}/bin"
CTF_DIR="${GOINFRE_DIR}/ctf"
CACHE_DIR="${GOINFRE_DIR}/.cache"

# Fichier de config des dépôts (priorité : --repos-file > ~/.config/goinfre_repos.conf > ./repos.conf)
REPOS_FILE="${REPOS_FILE:-}"
DEFAULT_REPOS=(
  "git@github-42:matcha-0x2A/matcha-0x2A.git|${GOINFRE_DIR}/matcha-0x2A"
)

# --- Couleurs & logs ----------------------------------------------------------
BLUE='\033[1;34m'
GREEN='\033[1;32m'
YELLOW='\033[1;33m'
RED='\033[1;31m'
NC='\033[0m'

info()    { echo -e "${BLUE}[*]${NC} $*"; }
success() { echo -e "${GREEN}[+]${NC} $*"; }
warn()    { echo -e "${YELLOW}[!]${NC} $*"; }
error()   { echo -e "${RED}[-]${NC} $*" >&2; }

# ==============================================================================
# 1. Arborescence de base
# ==============================================================================
setup_dirs() {
  info "Création de l'arborescence dans ${GOINFRE_DIR}..."
  mkdir -p \
    "${REPOS_DIR}" \
    "${TOOLS_DIR}" \
    "${BIN_DIR}" \
    "${CTF_DIR}/root-me" \
    "${CTF_DIR}/hackropole" \
    "${GOINFRE_DIR}/containers" \
    "${GOINFRE_DIR}/scratchpad/bin" \
    "${GOINFRE_DIR}/toolbox" \
    "${GOINFRE_DIR}/win10_vm-reverse-malware" \
    "${CACHE_DIR}"

  # Ajouter BIN_DIR au PATH dans ~/.zshrc / ~/.bashrc si absent
  local path_line="export PATH=\"${BIN_DIR}:\$PATH\""
  for rc in "${HOME}/.zshrc" "${HOME}/.bashrc"; do
    if [[ -f "${rc}" ]] && ! grep -Fq "${BIN_DIR}" "${rc}"; then
      echo "" >> "${rc}"
      echo "# Added by setup_goinfre.sh" >> "${rc}"
      echo "${path_line}" >> "${rc}"
      success "PATH mis à jour dans ${rc}"
    fi
  done

  success "Arborescence prête."
}

# ==============================================================================
# 2. Clones Git (configurables via repos.conf ou --repos-file)
# ==============================================================================
resolve_repos_file() {
  if [[ -n "${REPOS_FILE}" ]]; then
    echo "${REPOS_FILE}"
  elif [[ -f "${HOME}/.config/goinfre_repos.conf" ]]; then
    echo "${HOME}/.config/goinfre_repos.conf"
  elif [[ -f "${SCRIPT_DIR}/repos.conf" ]]; then
    echo "${SCRIPT_DIR}/repos.conf"
  fi
}

clone_one_repo() {
  local url="$1"
  local dest="$2"

  if [[ -d "${dest}/.git" ]]; then
    warn "Déjà cloné : ${dest} (pull ignoré pour ne pas écraser tes modifs)"
  else
    info "Clone de ${url} -> ${dest}"
    mkdir -p "$(dirname "${dest}")"
    git clone "${url}" "${dest}"
    success "Cloné : ${dest}"
  fi
}

setup_clones() {
  info "Clonage des dépôts Git..."
  local cfg
  cfg="$(resolve_repos_file || true)"

  if [[ -n "${cfg}" ]]; then
    if [[ ! -f "${cfg}" ]]; then
      error "Fichier de dépôts introuvable : ${cfg}"
      return 1
    fi
    info "Utilisation de la config : ${cfg}"
    local line url dest repo_name
    while IFS= read -r line || [[ -n "${line}" ]]; do
      # Nettoyer commentaires et espaces en début/fin
      line="${line%%#*}"
      read -r url dest _ <<< "${line}"
      [[ -z "${url}" ]] && continue

      if [[ -z "${dest}" ]]; then
        repo_name="$(basename "${url}" .git)"
        dest="${REPOS_DIR}/${repo_name}"
      elif [[ "${dest}" != /* ]]; then
        dest="${GOINFRE_DIR}/${dest}"
      fi

      clone_one_repo "${url}" "${dest}"
    done < "${cfg}"
  else
    warn "Aucun fichier repos.conf trouvé, utilisation de la liste par défaut."
    for entry in "${DEFAULT_REPOS[@]}"; do
      clone_one_repo "${entry%%|*}" "${entry##*|}"
    done
  fi
}

# ==============================================================================
# Scan des dépôts Git existants dans /goinfre/$USER -> génère repos.conf
# ==============================================================================
scan_repos() {
  local out_file="${REPOS_FILE:-${SCRIPT_DIR}/repos.conf}"
  info "Scan des dépôts Git dans ${GOINFRE_DIR}..."

  local tmp_file
  tmp_file="$(mktemp)"
  cat <<EOF > "${tmp_file}"
# Généré automatiquement par setup_goinfre.sh --scan
# Format : URL_GIT [DESTINATION]
EOF

  local count=0
  while IFS= read -r gitdir; do
    local repo_dir url rel_dest
    repo_dir="$(dirname "${gitdir}")"
    url="$(git -C "${repo_dir}" remote get-url origin 2>/dev/null || true)"
    if [[ -z "${url}" ]]; then
      warn "Pas de remote 'origin' pour ${repo_dir} (ignoré)"
      continue
    fi
    rel_dest="${repo_dir#"${GOINFRE_DIR}/"}"
    echo "${url} ${rel_dest}" >> "${tmp_file}"
    success "Ajouté : ${url} -> ${rel_dest}"
    ((count++)) || true
  done < <(find "${GOINFRE_DIR}" -maxdepth 4 -name ".git" -type d 2>/dev/null | sort)

  mkdir -p "$(dirname "${out_file}")"
  mv "${tmp_file}" "${out_file}"
  success "${count} dépôt(s) enregistré(s) dans ${out_file}"
}

# ==============================================================================
# 3. Outils Reverse / Réseau (installation sans root dans ${TOOLS_DIR})
# ==============================================================================

install_ghidra() {
  local dest="${TOOLS_DIR}/ghidra"
  if [[ -d "${dest}" ]]; then
    warn "Ghidra déjà présent dans ${dest}"
    return 0
  fi

  info "Récupération de la dernière release de Ghidra..."
  local api_url="https://api.github.com/repos/NationalSecurityAgency/ghidra/releases/latest"
  local zip_url
  zip_url="$(curl -fsSL "${api_url}" | python3 -c '
import json, sys
data = json.load(sys.stdin)
for asset in data.get("assets", []):
    if asset["name"].endswith(".zip"):
        print(asset["browser_download_url"])
        break
')"

  if [[ -z "${zip_url}" ]]; then
    error "Impossible de trouver l'archive Ghidra sur GitHub."
    return 1
  fi

  local tmp_zip="/tmp/ghidra_latest.zip"
  info "Téléchargement : ${zip_url}"
  curl -fL --progress-bar "${zip_url}" -o "${tmp_zip}"

  info "Extraction dans ${TOOLS_DIR}..."
  unzip -q "${tmp_zip}" -d "${TOOLS_DIR}"
  rm -f "${tmp_zip}"

  local extracted
  extracted="$(find "${TOOLS_DIR}" -maxdepth 1 -type d -name "ghidra_*" | head -n 1)"
  if [[ -n "${extracted}" ]]; then
    mv "${extracted}" "${dest}"
    ln -sf "${dest}/ghidraRun" "${BIN_DIR}/ghidra"
    success "Ghidra installé -> commande 'ghidra' disponible dans ${BIN_DIR}"
  else
    error "Dossier Ghidra introuvable après extraction."
    return 1
  fi
}

install_radare2() {
  local src_dir="${TOOLS_DIR}/radare2"
  local prefix="${TOOLS_DIR}/radare2-install"
  if [[ -x "${prefix}/bin/r2" ]]; then
    warn "radare2 déjà installé dans ${prefix}"
    return 0
  fi

  info "Clonage et compilation de radare2 (sans root)..."
  if [[ ! -d "${src_dir}/.git" ]]; then
    git clone --depth 1 https://github.com/radareorg/radare2.git "${src_dir}"
  fi

  (
    cd "${src_dir}"
    ./configure --prefix="${prefix}"
    make -j"$(nproc)"
    make install
  )

  for bin in r2 radare2 rasm2 rabin2 radiff2 rafind2 ragg2 rahash2 rarun2; do
    if [[ -x "${prefix}/bin/${bin}" ]]; then
      ln -sf "${prefix}/bin/${bin}" "${BIN_DIR}/${bin}"
    fi
  done
  success "radare2 installé -> 'r2' disponible dans ${BIN_DIR}"
}

install_binary_ninja() {
  local dest="${TOOLS_DIR}/binaryninja"
  if [[ -d "${dest}" ]]; then
    warn "Binary Ninja déjà présent dans ${dest}"
    return 0
  fi

  local url="https://cdn.binary.ninja/installers/binaryninja_free_linux.zip"
  local tmp_zip="/tmp/binaryninja_free_linux.zip"

  info "Téléchargement de Binary Ninja Free (Linux)..."
  if ! curl -fL --progress-bar "${url}" -o "${tmp_zip}"; then
    warn "Échec du lien direct (${url})."
    warn "Télécharge manuellement depuis : https://binary.ninja/downloads/"
    return 1
  fi

  unzip -q "${tmp_zip}" -d "${TOOLS_DIR}"
  rm -f "${tmp_zip}"

  if [[ -x "${dest}/binaryninja" ]]; then
    ln -sf "${dest}/binaryninja" "${BIN_DIR}/binaryninja"
    success "Binary Ninja installé -> 'binaryninja' disponible dans ${BIN_DIR}"
  else
    warn "Vérifie le contenu de ${TOOLS_DIR} pour créer le lien vers binaryninja."
  fi
}

install_wireshark() {
  if command -v wireshark >/dev/null 2>&1; then
    success "Wireshark déjà disponible sur le système : $(command -v wireshark)"
    return 0
  fi

  if command -v flatpak >/dev/null 2>&1; then
    info "Installation de Wireshark via Flatpak (--user, sans root)..."
    flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
    flatpak install --user -y flathub org.wireshark.Wireshark
    cat <<'WRAPPER' > "${BIN_DIR}/wireshark"
#!/usr/bin/env bash
exec flatpak run org.wireshark.Wireshark "$@"
WRAPPER
    chmod +x "${BIN_DIR}/wireshark"
    success "Wireshark installé via Flatpak -> commande 'wireshark' disponible dans ${BIN_DIR}"
  else
    warn "Wireshark absent et flatpak indisponible. À installer manuellement ou via AppImage."
  fi
}

setup_tools() {
  info "Installation des outils dans ${TOOLS_DIR}..."
  install_ghidra || true
  install_radare2 || true
  install_binary_ninja || true
  install_wireshark || true
  success "Étape outils terminée."
}

# ==============================================================================
# Main
# ==============================================================================
usage() {
  cat <<EOF
Usage: $0 [OPTIONS] [MODE]

Modes :
  --all               Crée l'arborescence, clone les repos et installe tous les outils (défaut)
  --dirs              Crée uniquement l'arborescence et configure le PATH
  --clones            Crée l'arborescence et clone les dépôts Git
  --tools             Crée l'arborescence et installe les outils (Ghidra, radare2, Binary Ninja, Wireshark)
  --scan              Scanne /goinfre/$USER et enregistre tous les dépôts Git dans repos.conf

Options :
  -r, --repos-file F  Spécifie un fichier de liste de dépôts (sinon ~/.config/goinfre_repos.conf ou ./repos.conf)
  -h, --help          Affiche cette aide
EOF
}

MODE="--all"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --all|--dirs|--clones|--tools|--scan)
      MODE="$1"
      shift
      ;;
    -r|--repos-file)
      [[ $# -lt 2 ]] && { error "Argument manquant pour $1"; exit 1; }
      REPOS_FILE="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      error "Option inconnue : $1"
      usage
      exit 1
      ;;
  esac
done

case "${MODE}" in
  --all)
    setup_dirs
    setup_clones
    setup_tools
    ;;
  --dirs)
    setup_dirs
    ;;
  --clones)
    setup_dirs
    setup_clones
    ;;
  --tools)
    setup_dirs
    setup_tools
    ;;
  --scan)
    scan_repos
    ;;
esac

echo ""
success "Setup terminé ! Pense à exécuter : source ~/.zshrc (ou ~/.bashrc)"
