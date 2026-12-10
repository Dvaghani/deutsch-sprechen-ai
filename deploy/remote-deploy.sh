#!/bin/sh
# Runs ON the VM (as root, through `gcloud compute ssh`), from the directory the deploy copied
# compose.yaml and Caddyfile into. Usage: remote-deploy.sh <image> <public-ip>
set -eu

image="$1"
public_ip="$2"
dir=/opt/tutor

install -d -m 0755 "$dir"
install -m 0644 compose.yaml Caddyfile "$dir/"
if [ ! -f "$dir/.env" ]; then
	echo "missing $dir/.env (runtime settings); create it before deploying" >&2
	exit 1
fi
printf 'TUTOR_IMAGE=%s\nPUBLIC_IP=%s\n' "$image" "$public_ip" > "$dir/deploy.env"

registry_host="${image%%/*}"
gcloud auth configure-docker "$registry_host" --quiet >/dev/null 2>&1

cd "$dir"
docker compose --env-file deploy.env pull app
docker compose --env-file deploy.env up -d --remove-orphans
docker image prune -f >/dev/null

# Wait for the API (the first start downloads the models, about 1.1 GB).
i=0
until docker compose --env-file deploy.env exec -T app \
	python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" \
	>/dev/null 2>&1; do
	i=$((i + 1))
	if [ "$i" -ge 90 ]; then
		echo "API did not become healthy" >&2
		docker compose --env-file deploy.env logs --tail 80 app >&2
		exit 1
	fi
	sleep 5
done
echo "deployed $image"
