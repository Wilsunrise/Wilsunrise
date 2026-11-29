#!/bin/bash
# Calcul OpenFOAM de la voiture, dans l'image officielle opencfd/openfoam-default.
# Lancé par .github/workflows/cfd3d.yml : docker run … bash /work/generator/cfd/run.sh <cas> <échéance epoch>
# L'échéance (epoch, secondes) est l'heure à laquelle simpleFoam doit écrire et s'arrêter,
# pour laisser le temps à l'export et à la publication avant le délai du workflow.
CASE=$1
DEADLINE=$2
NP=4
export OMPI_ALLOW_RUN_AS_ROOT=1 OMPI_ALLOW_RUN_AS_ROOT_CONFIRM=1 OMPI_MCA_rmaps_base_oversubscribe=1
# le bashrc d'OpenFOAM n'accepte pas « set -u » : on le charge avant
# shellcheck disable=SC1090
source /usr/lib/openfoam/openfoam*/etc/bashrc || true
set -eo pipefail
command -v snappyHexMesh > /dev/null || { echo "OpenFOAM introuvable après le bashrc"; exit 1; }
cd "$CASE"
step() { echo "::group::$1"; local t=$SECONDS; shift; "$@"; echo "::endgroup::"; echo "  ($((SECONDS - t)) s)"; }
log() { local name=$1; shift; "$@" > "log.$name" 2>&1 || { tail -60 "log.$name"; return 1; }; tail -4 "log.$name"; }
par() { mpirun -np $NP "$@" -parallel; }

T0=$SECONDS
step "surfaceFeatureExtract" log surfaceFeatureExtract surfaceFeatureExtract
step "blockMesh" log blockMesh blockMesh
step "decomposePar" log decomposePar decomposePar -force
step "snappyHexMesh" log snappyHexMesh par snappyHexMesh -overwrite
MESH_S=$((SECONDS - T0))
for d in processor*; do rm -rf "$d/0"; cp -r 0.orig "$d/0"; done
step "checkMesh" log checkMesh par checkMesh -constant
grep -E "^\s+cells:" log.checkMesh | head -1 | tee mesh_cells.txt
step "potentialFoam" log potentialFoam par potentialFoam -writephi || echo "potentialFoam a échoué : départ sur le champ uniforme"

# garde-fou : à l'échéance, simpleFoam écrit le dernier état (et lance les sorties) puis s'arrête
( while [ "$(date +%s)" -lt "$DEADLINE" ]; do sleep 10; done
  sed -i 's/^stopAt .*/stopAt          writeNow;/' system/controlDict
  echo "échéance atteinte : stopAt writeNow" ) &
WATCH=$!
T1=$SECONDS
step "simpleFoam" log simpleFoam par simpleFoam
SOLVE_S=$((SECONDS - T1))
kill $WATCH 2>/dev/null || true
ITER=$(grep -E "^Time = " log.simpleFoam | tail -1 | awk '{print $3}')
echo "{\"mesh_seconds\": $MESH_S, \"solve_seconds\": $SOLVE_S, \"iterations\": ${ITER:-0}}" > run.json
cat run.json
ls -R postProcessing | head -40
