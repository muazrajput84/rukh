#!/bin/sh
# Starts Rukh on a hosting service such as Render (see "Put Rukh online" in README.md).
# Free plans have no permanent disk, so the data folder is empty on every start. "rukh run" loads the catalogue and
# sets up the demo student and the administrator account each time, from the passwords set in the service's settings
# (RUKH_DEMO_PASSWORD and RUKH_ADMIN_PASSWORD). It never prints them. With a persistent disk, RUKH_DATA_DIR points at
# a folder on that disk, which is created here if it is new.
set -e
export RUKH_OPEN_BROWSER=false
mkdir -p "${RUKH_DATA_DIR:-/app/var}"
rukh seed
exec rukh run --host 0.0.0.0 --port "${PORT:-8080}" --no-browser
