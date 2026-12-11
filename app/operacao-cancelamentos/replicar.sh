#!/bin/sh
set -eu
umask 077
work=$(mktemp -d)
trap 'rm -f "$work/registro.json" "$work/remoto.json"; rmdir "$work"' EXIT
release=$(systemctl show terakron-beta-publica.service --property=WorkingDirectory --value)
case "$release" in
    /opt/terakron-beta-publica-[0-9]* ) ;;
    *) exit 1 ;;
esac
exporter="$release/retorno_filtrado.py"
python=/opt/terakron/venv/bin/python
"$python" -IB "$exporter" --exportar-registro > "$work/registro.json"
"$python" -IB "$exporter" --conferir-registro < "$work/registro.json"
checksum=$(sha256sum "$work/registro.json")
digest=${checksum%% *}
case "$digest" in
    ''|*[!0-9a-f]*) echo 'SHA-256 do registro inválido.' >&2; exit 1 ;;
esac
if [ "${#digest}" -ne 64 ]; then
    echo 'SHA-256 do registro incompleto.' >&2
    exit 1
fi
remote="onedrive:TeraKron/Cancelamentos/Beta-publica/$digest.json"
rclone copyto --config /etc/terakron-onedrive/rclone.conf --immutable "$work/registro.json" "$remote"
rclone cat --config /etc/terakron-onedrive/rclone.conf "$remote" > "$work/remoto.json"
cmp "$work/registro.json" "$work/remoto.json"
