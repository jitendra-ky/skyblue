#!/usr/bin/env bash
# Run as root on the dedicated Ubuntu Lightsail instance after attaching the static IP.
set -euo pipefail
cd "$(dirname "$0")"
ip=$(python3 -c 'import ipaddress,sys; print(ipaddress.IPv4Address(sys.argv[1]))' "$1")
site=/etc/nginx/conf.d/tomato.conf
install -d -m 755 /var/www/tomato-acme
# Only disable the stock welcome site on this dedicated host.
if [[ $(readlink -f /etc/nginx/sites-enabled/default) == /etc/nginx/sites-available/default ]]; then
    unlink /etc/nginx/sites-enabled/default
fi
if [[ ! -f /etc/letsencrypt/live/$ip/fullchain.pem ]]; then
    sed "s/__IP__/$ip/g" http.conf > "$site"
    nginx -t
    systemctl reload nginx
    /snap/bin/certbot certonly --non-interactive --agree-tos --register-unsafely-without-email \
        --preferred-profile shortlived --ip-address "$ip" --webroot --webroot-path /var/www/tomato-acme
fi
install -d -m 755 /etc/letsencrypt/renewal-hooks/deploy
printf '#!/bin/sh\nnginx -t && systemctl reload nginx\n' > /etc/letsencrypt/renewal-hooks/deploy/tomato
chmod 755 /etc/letsencrypt/renewal-hooks/deploy/tomato
sed "s/__IP__/$ip/g" http.conf https.conf > "$site"
nginx -t
systemctl enable --now nginx
systemctl reload nginx
systemctl is-active snap.certbot.renew.timer
openssl x509 -in "/etc/letsencrypt/live/$ip/fullchain.pem" -noout -dates -ext subjectAltName
