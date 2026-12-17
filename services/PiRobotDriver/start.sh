#!/usr/bin/env bash

set -e

cd /app/services/PiRobotDriver/

# exec: python reemplaza a sh como PID 1 y recibe el SIGTERM de `docker/podman stop`.
exec python3 -m agent "$@"
