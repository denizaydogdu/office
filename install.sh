#!/bin/bash
# One-command setup (README "Install and first run"): asks the language first, writes office.json from
# office.example.json, creates the folders it points at, and starts the server. Interactive; run it from anywhere —
# it moves to its own folder first. An existing office.json (or the older ofis.json, which bin/names.py config_path
# still reads) is personal and never overwritten: the script then only creates missing folders and starts the
# server. Keys are read in any spelling through bin/names.py. bash 3.2 (macOS) compatible.
#
# Usage:  bash install.sh        (kurulum.sh, the old name, runs this file)
#
# Questions (an empty answer = the default in brackets):
#   0. Language / Dil: en or tr (the messages below and office.json `language`)
#   1. The office folder inside your Obsidian vault (vault_folder); its parent folder is treated as the vault, so it
#      must not be the home folder or ~/Documents
#   2. The Ar-Ge (research) working folder (projects.arge.path)
#   3. The name the office calls you (owner_name, 1-40 characters)
#   4. The office name shown on the page (office_name, 1-40 characters)
# At the end: lists the two steps left for you (trust the folders in Claude Code, let the sessions work unattended)
# and offers to start the server.

set -u

KLASOR="$(cd "$(dirname "$0")" && pwd)"
cd "$KLASOR"

DIL="en"
t() {  # t '<English>' '<Türkçe>': the text in the chosen language
  if [ "$DIL" = "tr" ]; then printf '%s\n' "$2"; else printf '%s\n' "$1"; fi
}
ac() {  # a leading ~ or ~/ -> $HOME; nothing else is touched
  case "$1" in
    "~") printf '%s' "$HOME" ;;
    "~/"*) printf '%s' "$HOME/${1#\~/}" ;;
    *) printf '%s' "$1" ;;
  esac
}
sor() {  # sor '<question (default)>' <default> -> the answer; empty or only spaces = the default
  local cevap
  printf '%s' "$1" >&2
  read -r cevap || cevap=""
  cevap="$(printf '%s' "$cevap" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')"
  printf '%s' "${cevap:-$2}"
}

# --- language (first) ---
while :; do
  secim="$(sor 'Language / Dil [en/tr] (en): ' 'en' | tr '[:upper:]' '[:lower:]')"
  case "$secim" in
    en|english) DIL="en"; break ;;
    tr|turkce|türkçe|turkish) DIL="tr"; break ;;
    *) echo "Please answer en or tr. / Lütfen en ya da tr yaz." ;;
  esac
done

t "Office setup" "Ofis kurulumu"
t "------------" "-------------"

# --- requirements ---
if ! command -v python3 >/dev/null 2>&1; then
  t "ERROR: python3 was not found. Python 3.9 or newer is required (README: Requirements)." \
    "HATA: python3 bulunamadı. Python 3.9 ya da üstü gerekli (README.tr.md: Gereksinimler)."
  exit 1
fi
if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'; then
  t "ERROR: python3 is $(python3 -V 2>&1 | cut -d' ' -f2); Python 3.9 or newer is required (README: Requirements)." \
    "HATA: python3 sürümü $(python3 -V 2>&1 | cut -d' ' -f2); Python 3.9 ya da üstü gerekli (README.tr.md: Gereksinimler)."
  exit 1
fi
if [ "$(uname -s)" != "Darwin" ]; then
  t "WARNING: this is not macOS. The office is built and tested on macOS; login autostart (launchd) is macOS only." \
    "UYARI: bu bilgisayar macOS değil. Ofis macOS'ta yazılıp sınandı; Mac'e her girişte başlatma (launchd) yalnız macOS'ta var."
fi
if ! command -v claude >/dev/null 2>&1; then
  t "WARNING: the 'claude' command is not on PATH. The CEO session and jobs cannot start;" \
    "UYARI: 'claude' komutu PATH'te değil. CEO oturumu ve işler başlamaz;"
  t "         install Claude Code and put 'claude' on PATH (README: Requirements)." \
    "         Claude Code'u kurup 'claude' komutunu PATH'e ekle (README.tr.md: Gereksinimler)."
fi

# --- office.json ---
# the config file in force, as the office reads it: office.json, else the older ofis.json, else the new office.json
AYAR="$(python3 -c 'import sys; sys.path.insert(0, "bin"); import names; print(names.config_path("."))')" || {
  t "ERROR: the config file could not be determined (bin/names.py)." "HATA: ayar dosyası belirlenemedi (bin/names.py)."
  exit 1
}
AYAR="$(basename "$AYAR")"

kasa_hatasi() {  # kasa_hatasi <folder> -> prints why the folder cannot be the office folder; empty = fine
  python3 - "$1" "$DIL" <<'PY'
import os, sys
folder, dil = sys.argv[1:3]
home = os.path.realpath(os.path.expanduser("~"))
real = os.path.realpath(os.path.expanduser(folder))
parent = os.path.dirname(real.rstrip(os.sep))  # the folder the office treats as the Obsidian vault (bin/ayarlar.py)
if not os.path.isabs(os.path.expanduser(folder)):
    print("The folder must be a full path (starting with / or ~)." if dil == "en" else
          "Klasör tam yol olmalı (/ ya da ~ ile başlamalı).")
elif real == home or parent in (home, os.path.join(home, "Documents")) or real == os.path.join(home, "Documents"):
    print(("Its parent folder is treated as your Obsidian vault, so it cannot be directly in your home folder or in "
           "~/Documents: every project under that folder would count as inside the vault. Use a folder inside a "
           "vault, e.g. ~/Documents/Obsidian Vault/Office.") if dil == "en" else
          ("Bu klasörün üstü Obsidian klasörü sayılır; bu yüzden doğrudan ev klasöründe ya da ~/Documents içinde "
           "olamaz: oradaki her proje Obsidian klasörünün içinde sayılırdı. Obsidian klasörünün içinde bir klasör seç, ör. "
           "~/Documents/Obsidian Vault/Office."))
PY
}

ad_hatasi() {  # ad_hatasi <name> -> prints why the name is refused (1-40 characters); empty = fine
  python3 - "$1" "$DIL" <<'PY'
import sys
name, dil = sys.argv[1:3]
if not 1 <= len(name.strip()) <= 40:
    print("Use 1 to 40 characters." if dil == "en" else "1 ile 40 karakter arası olmalı.")
PY
}

if [ -f "$AYAR" ]; then
  echo
  t "$AYAR already exists — your settings stay; it is never overwritten." \
    "$AYAR zaten var — ayarların duruyor, üzerine yazılmaz."
else
  AYAR="office.json"
  t "There is no office.json; it will be created from office.example.json." \
    "office.json yok; office.example.json'dan oluşturulacak."
  t "I will ask for the paths now. Leave an answer empty to take the default in brackets." \
    "Yolları şimdi soracağım. Boş bırakırsan parantez içindeki varsayılan kullanılır."
  echo
  if [ "$DIL" = "tr" ]; then VARS_SAHIP="Sahip"; VARS_AD="Ofis"; else VARS_SAHIP="Owner"; VARS_AD="Office"; fi
  while :; do
    KASA="$(sor "$(t 'The office folder in your Obsidian vault (~/Documents/Obsidian Vault/Office): ' \
                     'Obsidian klasöründeki ofis klasörü (~/Documents/Obsidian Vault/Office): ')" \
                "$HOME/Documents/Obsidian Vault/Office")"
    KASA="$(ac "$KASA")"
    hata="$(kasa_hatasi "$KASA")"
    [ -z "$hata" ] && break
    t "Not accepted: $hata" "Kabul edilmedi: $hata"
  done
  ARGE="$(ac "$(sor "$(t 'The Ar-Ge (research) working folder (~/ofis-arge): ' 'Ar-Ge çalışma klasörü (~/ofis-arge): ')" \
                     "$HOME/ofis-arge")")"
  while :; do
    SAHIP="$(sor "$(t "The name the office calls you ($VARS_SAHIP): " "Ofisin sana hitap edeceği ad ($VARS_SAHIP): ")" \
                 "$VARS_SAHIP")"
    hata="$(ad_hatasi "$SAHIP")"
    [ -z "$hata" ] && break
    t "Not accepted: $hata" "Kabul edilmedi: $hata"
  done
  while :; do
    AD="$(sor "$(t "The office name shown on the page ($VARS_AD): " "Sayfada görünen ofis adı ($VARS_AD): ")" "$VARS_AD")"
    hata="$(ad_hatasi "$AD")"
    [ -z "$hata" ] && break
    t "Not accepted: $hata" "Kabul edilmedi: $hata"
  done

  if python3 - "$KASA" "$ARGE" "$SAHIP" "$AD" "$DIL" <<'PY'
import json, sys
sys.path.insert(0, "bin")
import names
kasa, arge, sahip, ad, dil = sys.argv[1:6]
with open(names.EXAMPLE_FILE, encoding="utf-8") as f:
    cfg = names.canon_config(json.load(f))  # the template's keys in the write form (already English)
C = names.CONFIG
cfg[C.LANGUAGE] = dil
cfg[C.VAULT_FOLDER] = kasa
cfg[C.PROJECTS]["arge"]["path"] = arge
cfg[C.OWNER_NAME] = sahip.strip()
cfg[C.OFFICE_NAME] = ad.strip()
with open(names.CONFIG_FILE, "w", encoding="utf-8") as f:
    json.dump(cfg, f, ensure_ascii=False, indent=2)
    f.write("\n")
PY
  then
    t "office.json written (the rest of office.example.json is kept as it is)." \
      "office.json yazıldı (office.example.json'un geri kalanı olduğu gibi duruyor)."
  else
    t "ERROR: office.json could not be written." "HATA: office.json yazılamadı."
    exit 1
  fi
fi

# --- folders ---
# line 1: the vault folder, line 2: the Ar-Ge folder (empty when missing); a leading ~ expanded
YOLLAR="$(python3 - "$AYAR" "$DIL" <<'PY'
import json, os, sys
sys.path.insert(0, "bin")
import names
ayar, dil = sys.argv[1:3]
try:
    with open(ayar, encoding="utf-8") as f:
        cfg = names.canon_config(json.load(f))  # vault_folder / vault_ofis, projects / projeler, …: any spelling
except Exception as e:
    print((f"ERROR: {ayar} could not be read" if dil == "en" else f"HATA: {ayar} okunamadı")
          + f" ({type(e).__name__}: {e})", file=sys.stderr)
    sys.exit(1)
vault = cfg.get(names.CONFIG.VAULT_FOLDER, "")
projects = cfg.get(names.CONFIG.PROJECTS) or {}
arge = projects.get("arge") if isinstance(projects, dict) else None
arge = arge.get(names.CONFIG.PROJECTS.PATH, "") if isinstance(arge, dict) else ""
for p in (vault, arge):
    print(os.path.expanduser(p) if isinstance(p, str) and p else "")
PY
)" || YOLLAR=""
KASA_YOL="$(printf '%s\n' "$YOLLAR" | sed -n 1p)"
ARGE_YOL="$(printf '%s\n' "$YOLLAR" | sed -n 2p)"
for yol in "$KASA_YOL" "$ARGE_YOL"; do
  [ -z "$yol" ] && continue
  [ -d "$yol" ] && continue
  if mkdir -p -- "$yol" 2>/dev/null; then
    t "Folder created: $yol" "Klasör oluşturuldu: $yol"
  else
    t "WARNING: the folder could not be created: $yol (create it yourself: mkdir -p \"$yol\")" \
      "UYARI: klasör oluşturulamadı: $yol (elle oluştur: mkdir -p \"$yol\")"
  fi
done

# --- Claude Code trust ---
echo
t "Log in to Claude Code if you have not: run claude, then /login (your Claude subscription, or an Anthropic Console account; README: Connecting Claude)." \
  "Claude Code'a giriş yapmadıysan: claude çalıştır, sonra /login (Claude aboneliğin ya da bir Anthropic Console hesabı; README.tr.md: Claude'u bağlamak)."
echo
t "Two steps are left for you, before your first chat message (in a second Terminal window if the server runs here):" \
  "İlk sohbet mesajından önce iki adım sana kalıyor (sunucu bu terminalde çalışıyorsa ikinci bir Terminal penceresinde):"
echo
t "1) Trust the folders in Claude Code. It does not start a session in a folder it does not trust; once per folder," \
  "1) Klasörleri Claude Code'a güvenilir tanıt. Claude Code güvenmediği bir klasörde oturum başlatmaz; her klasörde"
t "   run claude, accept the trust prompt, then type /exit:" \
  "   bir kez claude çalıştır, güven sorusunu onayla, sonra /exit yaz:"
echo
t "  cd \"$KLASOR\" && claude     # this repository (the CEO works here), then /exit" \
  "  cd \"$KLASOR\" && claude     # bu depo (CEO burada çalışır), sonra /exit"
if [ -n "$ARGE_YOL" ]; then
  t "  cd \"$ARGE_YOL\" && claude    # the Ar-Ge folder, then /exit" \
    "  cd \"$ARGE_YOL\" && claude    # Ar-Ge klasörü, sonra /exit"
fi
echo
t "A job in a folder that is not trusted yet is not lost: it waits in the queue and starts once you accept." \
  "Güvenilmeyen bir klasörün işi kaybolmaz: sırada bekler, onay verince başlar."
t "The same holds for every project folder you add later (the Settings tab shows the command)." \
  "Sonradan eklediğin her proje klasörü için de aynısı geçerli (Ayarlar sekmesi komutu gösterir)."
echo
t "2) Let the sessions work unattended: background sessions cannot answer a permission prompt (README: Install, step 5)." \
  "2) Oturumların gözetimsiz çalışabilmesini sağla: arka plan oturumları izin sorusunu cevaplayamaz (README.tr.md: Kurulum ve ilk çalıştırma, 5. adım)."

# --- server ---
GUNLUK="$(python3 -c 'import sys; sys.path.insert(0, "bin"); import autostart, names; print(names.AUTOSTART_LOG_DIR + "/" + autostart.LOG_NAME)')"
echo
t "Choice 1 takes this terminal: do the two steps above in a second window." \
  "1. seçenek bu terminali meşgul eder: yukarıdaki iki adımı ikinci bir pencerede yap."
t "How should the server start?" "Sunucu nasıl başlasın?"
t "  1) Now, in this terminal    (Ctrl-C stops it)" "  1) Şimdi, bu terminalde   (kapatmak için Ctrl-C)"
t "  2) At login                 (macOS launchd; log: $GUNLUK)" \
  "  2) Mac'e her girişte       (macOS launchd; günlüğü $GUNLUK)"
t "                              (a vault under ~/Documents or iCloud needs Full Disk Access: README, Troubleshooting)" \
  "                             (~/Documents ya da iCloud'daki bir Obsidian klasörü Tam Disk Erişimi ister: README.tr.md, Sorun giderme)"
t "  3) Do not start it — I will start it myself" "  3) Başlatma — kendim başlatacağım"
SECIM="$(sor "$(t 'Choice (1): ' 'Seçim (1): ')" '1')"
case "$SECIM" in
  2)
    echo
    if python3 bin/autostart.py install; then
      python3 bin/autostart.py status
      echo
      t "The server starts at login; page: http://127.0.0.1:8800" \
        "Sunucu Mac'e her girişte başlar; sayfa: http://127.0.0.1:8800"
    else
      t "WARNING: autostart could not be installed; start the server yourself: python3 bin/server.py" \
        "UYARI: otomatik başlatma kurulamadı; sunucuyu kendin başlat: python3 bin/server.py"
    fi
    ;;
  3)
    echo
    t "Setup is done. To start the server:  python3 bin/server.py" \
      "Kurulum bitti. Sunucuyu başlatmak için:  python3 bin/server.py"
    ;;
  *)
    echo
    exec python3 bin/server.py
    ;;
esac
