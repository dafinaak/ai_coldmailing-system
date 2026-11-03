#!/bin/bash
# Vendos celesin e AI-se te .env dhe provo menjehere a punon.
#
#   ./werkzeuge/celesi-ai.sh sk-ant-xxxxx
#   ./werkzeuge/celesi-ai.sh sk-ant-xxxxx claude-sonnet-5-5    # model tjeter
#
# Vendos DY rreshta njeheresh, sepse vetem njeri nuk mjafton:
#   ANTHROPIC_API_KEY  - celesi i ri
#   KI_MODELL          - emri i modelit
# Pa te dytin mbetet "gpt-4.1-mini", qe Anthropic nuk e njeh, dhe cdo
# pyetje deshton me "model not found".
#
# Celesi i vjeter i OpenAI-t mbetet aty, i paprekur - thjesht nuk
# perdoret me: pipeline/ki.py e pyet Anthropic-un para tij.
#
# .env ruhet si .env.para-<stempel> para cdo ndryshimi.
set -euo pipefail
cd "$(dirname "$0")/.."

CELESI="${1:?Perdorimi: ./werkzeuge/celesi-ai.sh sk-ant-xxxxx [modeli]}"
MODELI="${2:-claude-haiku-5-5}"

case "$CELESI" in
  sk-ant-*) ;;
  *) echo "NDALIM: celesat e Anthropic-ut fillojne me 'sk-ant-'."
     echo "        Ky fillon me '${CELESI:0:8}...' - a e kopjove te plote?"
     exit 2 ;;
esac

STEMPEL=$(date +%Y%m%d-%H%M)
cp .env ".env.para-$STEMPEL"
echo "kopja e ruajtjes: .env.para-$STEMPEL"

# Hiq rreshtat e vjeter te ketyre dy celesave dhe shkruaji nga e para.
# grep -v eshte me i sigurt se sed -i me nje celes qe mund te kete '/'.
grep -v -E '^(ANTHROPIC_API_KEY|KI_MODELL)=' .env > .env.i-ri || true
printf '%s\n' "ANTHROPIC_API_KEY=$CELESI" "KI_MODELL=$MODELI" >> .env.i-ri
mv .env.i-ri .env
echo "u shkruan: ANTHROPIC_API_KEY (${#CELESI} shkronja) dhe KI_MODELL=$MODELI"

echo
echo "--- prova: a pergjigjet? ---"
( set -a; . ./.env; set +a
  .venv/bin/python -I -c "
import sys; sys.path.insert(0, '.')
from pipeline.ki import KI
k = KI()
print(f'ofruesi: {k.anbieter} | modeli: {k.model}')
pergjigje = k.frage('Pergjigju me nje fjale te vetme.', 'Sa bejne 2+2?')
print('pergjigjja:', pergjigje.strip()[:60])
print()
print('NE RREGULL - celesi punon.')" )
